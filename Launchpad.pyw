import base64
import ctypes
import json
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from urllib.parse import parse_qs, urlsplit
import xml.etree.ElementTree as ET


GRASS = ('FIntFRMMinGrassDistance', 'FIntFRMMaxGrassDistance',
         'FIntGrassMovementReducedMotionFactor')
MESH = tuple('DFIntCSGLevelOfDetailSwitchingDistance' + suffix
             for suffix in ('', 'L12', 'L23', 'L34'))
RENDERERS = {'Direct3D 11': 'FFlagDebugGraphicsPreferD3D11',
             'Vulkan': 'FFlagDebugGraphicsPreferVulkan',
             'OpenGL': 'FFlagDebugGraphicsPreferOpenGL'}
TEXTURE = ('DFFlagTextureQualityOverrideEnabled', 'DFIntTextureQualityOverride')
BOOL_FLAGS = {'No default grass': GRASS, 'Gray sky': ('FFlagDebugSkyGray',),
              'Pause voxel lighting': ('DFFlagDebugPauseVoxelizer',),
              'Preserve DPI render quality': ('DFFlagDisableDPIScale',),
              'Alt+Enter fullscreen mode': ('FFlagHandleAltEnterFullscreenManually',)}
MSAA = 'FIntDebugForceMSAASamples'
QUALITY = 'DFIntDebugFRMQualityLevelOverride'
FAST_MODE_FLAGS = {**dict.fromkeys(GRASS + MESH, '0'),
                   TEXTURE[0]: 'True', TEXTURE[1]: '0', MSAA: '1', QUALITY: '3'}
MANAGED = set(MESH + TEXTURE + (MSAA, QUALITY)) | set(RENDERERS.values())
MANAGED.update(flag for keys in BOOL_FLAGS.values() for flag in keys)
DEFAULT = 'Roblox default'
KEEP = 'Keep current'
GLOBAL_FIELDS = {'FPS limit': ('int', 'FramerateCap'),
                 'Starting quality': ('token', 'SavedQualityLevel'),
                 'Fullscreen': ('bool', 'Fullscreen'),
                 'Max quality': ('bool', 'MaxQualityEnabled'),
                 'Vignette': ('bool', 'VignetteEnabled'),
                 'Performance stats': ('bool', 'PerformanceStatsVisible'),
                 'VR mode': ('bool', 'VREnabled'),
                 'Master volume': ('float', 'MasterVolume'),
                 'Studio volume': ('float', 'MasterVolumeStudio'),
                 'Party voice volume': ('float', 'PartyVoiceVolume'),
                 'Voice chat volume': ('float', 'VoiceChatVolume'),
                 'Mouse sensitivity': ('float', 'MouseSensitivity'),
                 'Shift lock': ('token', 'ControlMode'),
                 'Invert vertical camera': ('bool', 'CameraYInverted'),
                 'Haptic strength': ('float', 'HapticStrength'),
                 'Interface transparency': ('float', 'PreferredTransparency'),
                 'Reduce Roblox motion': ('bool', 'ReducedMotion'),
                 'Text size': ('token', 'PreferredTextSize'),
                 'Player list layout': ('token', 'PeoplePageLayout')}
PERCENT_OPTIONS = ('0%', '25%', '50%', '75%', '100%')
FIELD_CHOICES = {'FPS limit': ('-1', '30', '60', '120', '144', '240'),
                 'Starting quality': tuple(map(str, range(11))),
                 'Text size': ('Standard', 'Medium', 'Large', 'Extra large'),
                 'Player list layout': ('Layout 0', 'Layout 1'),
                 'Mouse sensitivity': ('0.1', '0.25', '0.5', '1', '2')}
PERCENT_FIELDS = {'Master volume', 'Studio volume', 'Party voice volume', 'Voice chat volume',
                  'Haptic strength', 'Interface transparency'}
FLAG_PATH = Path('ClientSettings', 'ClientAppSettings.json')
GLOBAL_PATH = Path('GlobalBasicSettings_13.xml')
BACKGROUND = '#111111'
SIDEBAR = '#171717'
PANEL = '#1a1a1a'
CONTROL = '#252525'
BORDER = '#353535'
TEXT = '#f2f2f2'
MUTED = '#b0b0b0'
ACCENT = '#e0e0e0'
EFFECT_HINTS = (
    'Hide the client’s default grass.',
    'Use a neutral sky where the client allows it.',
    'Pause voxel lighting updates.',
    'Keep render quality when Windows display scaling is on.',
    'Use the fullscreen behavior selected by this override.',
)
PAGES = ('Play', 'Graphics', 'Player & audio', 'Input & accessibility', 'Write preview')
SETTING_HINTS = {
    'Rendering API': 'Choose the graphics backend Roblox should prefer.',
    'Texture quality': 'Override texture detail. Level 0 uses the lowest quality.',
    'MSAA samples': 'Soften jagged edges at the cost of extra GPU work.',
    'Mesh level': 'Set how far detailed meshes stay visible. Level 0 favors performance.',
    'Graphics quality override': 'Set the rendering quality level for the client.',
    'FPS limit': 'Cap frames per second. Enter −1 for Roblox’s default.',
    'Starting quality': 'Set the saved graphics quality level used when Roblox starts.',
    'Fullscreen': 'Open the Roblox player in fullscreen.',
    'Max quality': 'Allow higher quality settings in the client.',
    'Vignette': 'Adjust darkening around the edges of the picture.',
    'Performance stats': 'Show the client’s stats overlay.',
    'VR mode': 'Set Roblox’s VR preference for supported headsets.',
    'Master volume': 'Set overall Roblox player volume as a percentage.',
    'Studio volume': 'Set Roblox Studio volume as a percentage.',
    'Party voice volume': 'Adjust the playback level for party voices.',
    'Voice chat volume': 'Adjust the playback level for in-game voices.',
    'Mouse sensitivity': 'Set how strongly the camera responds to mouse movement.',
    'Shift lock': 'Set the saved preference for locking the camera with Shift.',
    'Invert vertical camera': 'Reverse up and down camera movement.',
    'Haptic strength': 'Set the intensity of controller feedback.',
    'Interface transparency': 'Set the saved transparency level for supported UI.',
    'Reduce Roblox motion': 'Reduce animations in supported Roblox interfaces.',
    'Text size': 'Set the preferred size for supported Roblox text.',
    'Player list layout': 'Select one of the client’s saved player list layouts.',
}


def json_bytes(value):
    return (json.dumps(value, indent=2, ensure_ascii=False) + '\n').encode('utf-8')


def existing_bytes(path):
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def json_object(raw):
    if raw is None:
        return {}
    result = json.loads(raw.decode('utf-8-sig'))
    if not isinstance(result, dict):
        raise ValueError('The JSON settings file must contain an object.')
    return result


def game_place_id(value):
    value = value.strip()
    if re.fullmatch(r'[0-9]{1,19}', value):
        place_id = value
    else:
        link = urlsplit(value if '://' in value else f'https://{value}')
        query = parse_qs(link.query, keep_blank_values=True)
        private_fields = {'privateserverlinkcode', 'accesscode', 'linkcode', 'gameinstanceid'}
        if private_fields.intersection(key.lower() for key in query):
            raise ValueError('Use a public Roblox game link or its place ID.')
        place_id = ''
        if link.scheme in ('http', 'https') and link.netloc.lower() in ('www.roblox.com', 'roblox.com'):
            public_game = re.fullmatch(r'/(?:[a-z]{2}(?:-[a-z]{2})?/)?games/([0-9]{1,19})(?:/[^/]*)?/?',
                                       link.path, re.IGNORECASE)
            if public_game:
                place_id = public_game[1]
            elif link.path.rstrip('/') == '/games/start' and len(query.get('placeId', ())) == 1:
                place_id = query['placeId'][0]
        elif link.scheme == 'roblox' and link.netloc.lower() == 'experiences' and link.path == '/start':
            if len(query.get('placeId', ())) == 1:
                place_id = query['placeId'][0]
        elif link.scheme == 'roblox' and not link.path and not link.query:
            native = re.fullmatch(r'placeId=([0-9]{1,19})', link.netloc)
            if native:
                place_id = native[1]
    if not re.fullmatch(r'[0-9]{1,19}', place_id) or not 1 <= int(place_id) <= 2**63 - 1:
        raise ValueError('Paste a public Roblox game link or enter a valid numeric place ID.')
    return str(int(place_id))


def edit_flags(raw, flags):
    old = json_object(raw)
    new = {key: value for key, value in old.items() if key not in MANAGED}
    new.update(flags)
    return raw if new == old else json_bytes(new)


def fast_mode_profile(flags):
    profile = FAST_MODE_FLAGS.copy()
    if str(flags.get(QUALITY)) in ('1', '2', '3'):
        profile[QUALITY] = flags[QUALITY]
    return profile


def edit_globals(raw, updates):
    if not updates:
        return raw
    if raw is None:
        raise ValueError('Open Roblox once to create its preferences file before editing these settings.')
    root = ET.fromstring(raw, parser=ET.XMLParser(target=ET.TreeBuilder(insert_comments=True)))
    properties = root.find("./Item[@class='UserGameSettings']/Properties")
    if properties is None:
        raise ValueError('The Roblox preferences file has no UserGameSettings block.')
    changed = False
    for (tag, name), value in updates.items():
        element = properties.find(f"*[@name='{name}']")
        if element is None:
            element = ET.SubElement(properties, tag, {'name': name})
        elif element.tag != tag:
            raise ValueError(f'Unexpected property type for {name}.')
        if element.text != value:
            element.text = value
            changed = True
    return ET.tostring(root, encoding='utf-8', xml_declaration=True) if changed else raw


def write_file(path, data):
    if data is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            handle.write(data)
            handle.close()
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def encoded(data):
    return None if data is None else base64.b64encode(data).decode('ascii')


def decoded(value):
    return None if value is None else base64.b64decode(value, validate=True)


class Client:
    def __init__(self, local):
        self.directory = local / 'Roblox'
        self.journal = local / 'LaunchpadForRoblox' / 'last-change.json'
        self.fast_session = self.journal.with_name('fast-mode-session.json')
        self.preferences = self.journal.with_name('preferences.json')

    def player(self):
        versions = self.directory / 'Versions'
        candidates = [p for p in versions.glob('version-*/RobloxPlayerBeta.exe') if p.is_file()]
        return max(candidates, key=lambda p: (p.stat().st_mtime_ns, str(p)), default=None)

    def target(self, relative):
        valid_flag = (len(relative.parts) == 4 and relative.parts[0] == 'Versions'
                      and relative.parts[1].startswith('version-') and relative.parts[2:] == FLAG_PATH.parts)
        if relative != GLOBAL_PATH and not valid_flag:
            raise ValueError('The saved undo path is invalid.')
        root = self.directory.resolve()
        path = root / relative
        if not path.resolve().is_relative_to(root):
            raise ValueError('The settings path resolves outside the Roblox folder.')
        return path

    def flag_path(self, player):
        return self.target(player.parent.relative_to(self.directory) / FLAG_PATH)

    def configured_flags(self, player):
        path = self.flag_path(player)
        recovery = json_object(existing_bytes(self.fast_session))
        if recovery and path == self.target(Path(recovery['path'])):
            return json_object(decoded(recovery['before']))
        return json_object(existing_bytes(path))

    def start_fast_mode(self, player):
        path = self.flag_path(player)
        before = existing_bytes(path)
        flags = json_object(before)
        optimized = flags | fast_mode_profile(flags)
        if flags == optimized:
            return False
        after = json_bytes(optimized)
        relative = player.parent.relative_to(self.directory) / FLAG_PATH
        recovery = {'path': relative.as_posix(), 'before': encoded(before), 'after': encoded(after)}
        write_file(self.fast_session, json_bytes(recovery))
        if existing_bytes(path) != before:
            self.fast_session.unlink(missing_ok=True)
            raise ValueError('Roblox graphics settings changed during launch. Try again.')
        write_file(path, after)
        return True

    def restore_fast_mode(self):
        recovery = json_object(existing_bytes(self.fast_session))
        if not recovery:
            return False
        path = self.target(Path(recovery['path']))
        current = existing_bytes(path)
        before, after = decoded(recovery['before']), decoded(recovery['after'])
        if current == after:
            write_file(path, before)
        elif current is not None and current != before:
            active = json_object(current)
            previous = json_object(before)
            temporary = json_object(after)
            restored = active.copy()
            for key in FAST_MODE_FLAGS:
                value = temporary[key]
                if active.get(key) == value and previous.get(key) != value:
                    if key in previous:
                        restored[key] = previous[key]
                    else:
                        restored.pop(key)
            if restored != active:
                write_file(path, json_bytes(restored))
        self.fast_session.unlink(missing_ok=True)
        return True

    def apply(self, player, flags, updates):
        relative_flag = player.parent.relative_to(self.directory) / FLAG_PATH
        flag_file = self.target(relative_flag)
        global_file = self.target(GLOBAL_PATH)
        previous_flags = existing_bytes(flag_file)
        previous_globals = existing_bytes(global_file) if updates else None
        edits = {relative_flag: (previous_flags, edit_flags(previous_flags, flags)),
                 GLOBAL_PATH: (previous_globals, edit_globals(previous_globals, updates))}
        changed = {path.as_posix(): {'before': encoded(before), 'after': encoded(after)}
                   for path, (before, after) in edits.items() if before != after}
        if not changed:
            return 0
        previous_journal = existing_bytes(self.journal)
        write_file(self.journal, json_bytes(changed))
        completed = []
        try:
            for name, pair in changed.items():
                target = self.target(Path(name))
                if existing_bytes(target) != decoded(pair['before']):
                    raise ValueError(f'{target.name} changed during Apply. Try again.')
                write_file(target, decoded(pair['after']))
                completed.append((target, pair))
        except (OSError, ValueError):
            for target, pair in reversed(completed):
                if existing_bytes(target) == decoded(pair['after']):
                    write_file(target, decoded(pair['before']))
            write_file(self.journal, previous_journal)
            raise
        return len(changed)

    def undo(self):
        journal = json_object(existing_bytes(self.journal))
        files = []
        for name, pair in journal.items():
            target = self.target(Path(name))
            before, after = decoded(pair['before']), decoded(pair['after'])
            current = existing_bytes(target)
            if current not in (before, after):
                raise ValueError(f'{target.name} changed after Apply. The backup is still available in {self.journal.parent}.')
            if current != before:
                files.append((target, before))
        for target, before in files:
            write_file(target, before)
        self.journal.unlink(missing_ok=True)
        return len(files)


def roblox_is_running():
    result = subprocess.run(['tasklist.exe', '/FI', 'IMAGENAME eq RobloxPlayerBeta.exe', '/FO', 'CSV', '/NH'],
                            capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW, check=True)
    return b'"robloxplayerbeta.exe"' in result.stdout.lower()


class Launchpad:
    def __init__(self, root):
        self.root = root
        self.client = Client(Path(os.environ['LOCALAPPDATA']))
        self.vars = {}
        self.status = tk.StringVar(value='Ready')
        self.target_label = tk.StringVar()
        self.page_title = tk.StringVar()
        self.game_input = tk.StringVar()
        self.apply_launch_label = tk.StringVar(value='Apply and open Roblox')
        self.fast_mode = tk.BooleanVar(value=True)
        self.detected_graphics = tk.StringVar()
        self.fast_process = None
        self.fast_timer = None
        self.current_page = None
        self.nav_y = 0
        self.nav_timer = None
        self.preview_timer = None
        self.scrollers = {}
        animation_enabled = ctypes.c_int()
        ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(animation_enabled), 0)
        self.animate = bool(animation_enabled.value)
        self.root.title('Launchpad for Roblox')
        icon = Path(__file__).with_name('Launchpad.ico')
        if icon.is_file():
            self.root.iconbitmap(default=str(icon))
        self.root.geometry(f'{min(1240, root.winfo_screenwidth() - 60)}x{min(820, root.winfo_screenheight() - 100)}')
        self.root.minsize(900, 590)
        self.root.configure(bg=BACKGROUND)

        style = ttk.Style(root)
        style.theme_use('clam')
        style.configure('.', font=('Segoe UI', 10), foreground=TEXT, background=BACKGROUND,
                        bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER, focuscolor=ACCENT)
        style.configure('TButton', background=CONTROL, padding=(12, 8))
        style.map('TButton', background=[('pressed', BORDER), ('active', '#323232')])
        style.configure('Accent.TButton', background=ACCENT, foreground='#151515',
                        font=('Segoe UI Semibold', 10), padding=(16, 8),
                        bordercolor=ACCENT, lightcolor=ACCENT, darkcolor=ACCENT)
        style.map('Accent.TButton', background=[('pressed', '#c4c4c4'), ('active', '#ffffff')])
        for name, color, foreground in [('Nav.TButton', SIDEBAR, MUTED), ('ActiveNav.TButton', CONTROL, TEXT)]:
            style.configure(name, background=color, foreground=foreground, bordercolor=color,
                            lightcolor=color, darkcolor=color, anchor='w', padding=(12, 8))
            style.map(name, background=[('active', '#303030')], foreground=[('active', TEXT)])
        style.configure('Card.TFrame', background=PANEL)
        style.configure('Setting.TLabel', background=PANEL, font=('Segoe UI Semibold', 11))
        style.configure('Section.TLabel', font=('Segoe UI Semibold', 13))
        style.configure('Hint.TLabel', background=PANEL, foreground=MUTED, font=('Segoe UI', 10))
        style.configure('Status.TLabel', foreground=MUTED, font=('Segoe UI', 9))
        style.configure('Vertical.TScrollbar', background='#454545', troughcolor=BACKGROUND,
                        lightcolor='#454545', darkcolor='#454545', bordercolor=BACKGROUND,
                        arrowcolor=MUTED, arrowsize=12, gripcount=0)
        style.map('Vertical.TScrollbar', background=[('pressed', '#686868'), ('active', '#565656')])
        style.configure('Game.TEntry', fieldbackground=CONTROL, insertcolor=TEXT,
                        padding=(11, 9), font=('Segoe UI', 11))
        style.configure('Switch.TCheckbutton', background=PANEL)
        style.map('Switch.TCheckbutton', background=[('active', PANEL)])
        self.switch_images = tuple(self.switch_image(selected) for selected in (False, True))
        style.element_create('Launchpad.switch', 'image', self.switch_images[0],
                             ('selected', self.switch_images[1]))
        style.layout('Switch.TCheckbutton', [
            ('Checkbutton.focus', {'sticky': 'nswe', 'children': [
                ('Launchpad.switch', {'side': 'left', 'sticky': 'w'}),
            ]}),
        ])
        style.configure('TCombobox', fieldbackground=CONTROL, background=CONTROL,
                        arrowcolor=ACCENT, padding=(10, 6), insertcolor=TEXT)
        style.map('TCombobox', fieldbackground=[('readonly', CONTROL)],
                  foreground=[('readonly', TEXT)], selectbackground=[('readonly', CONTROL)],
                  selectforeground=[('readonly', TEXT)])
        root.option_add('*TCombobox*Listbox.background', CONTROL)
        root.option_add('*TCombobox*Listbox.foreground', TEXT)
        root.option_add('*TCombobox*Listbox.selectBackground', ACCENT)
        root.option_add('*TCombobox*Listbox.selectForeground', '#151515')

        sidebar = tk.Frame(root, bg=SIDEBAR, width=205)
        sidebar.pack(side='left', fill='y')
        sidebar.pack_propagate(False)
        identity = tk.Frame(sidebar, bg=SIDEBAR, padx=21, pady=24)
        identity.pack(fill='x')
        tk.Label(identity, text='Launchpad', font=('Segoe UI Semibold', 21), bg=SIDEBAR, fg=TEXT).pack(anchor='w')
        tk.Label(identity, text='Roblox desktop launcher', font=('Segoe UI', 9), bg=SIDEBAR, fg=MUTED).pack(anchor='w')
        tk.Frame(sidebar, height=1, bg=BORDER).pack(fill='x', padx=20, pady=(0, 16))
        nav = tk.Frame(sidebar, bg=SIDEBAR, height=len(PAGES) * 44)
        nav.pack(fill='x', padx=11)
        nav.pack_propagate(False)
        self.nav_rail = tk.Canvas(nav, width=12, highlightthickness=0, bg=SIDEBAR)
        self.nav_rail.pack(side='left', fill='y')
        self.nav_buttons = {}
        for index, title in enumerate(PAGES):
            button = ttk.Button(nav, text=title, command=lambda title=title: self.show_page(title), style='Nav.TButton')
            button.place(x=12, y=index * 44, relwidth=1, width=-15, height=38)
            self.nav_buttons[title] = button
        tk.Frame(root, width=1, bg=BORDER).pack(side='left', fill='y')
        ttk.Button(sidebar, text='Open Roblox folder', style='Nav.TButton', command=self.open_folder).pack(
            side='bottom', fill='x', padx=14, pady=16)

        body = ttk.Frame(root, padding=(27, 20, 27, 16))
        body.pack(side='left', fill='both', expand=True)
        header = ttk.Frame(body)
        header.pack(fill='x', pady=(0, 15))
        tk.Label(header, textvariable=self.page_title, font=('Segoe UI Semibold', 24), anchor='w',
                 bg=BACKGROUND, fg=TEXT).pack(side='left')
        tk.Label(header, textvariable=self.target_label, font=('Segoe UI', 9),
                 bg=BACKGROUND, fg=MUTED).pack(side='right')

        footer = ttk.Frame(body)
        footer.pack(side='bottom', fill='x', pady=(12, 0))
        tk.Frame(footer, height=1, bg=BORDER).pack(fill='x', pady=(0, 10))
        ttk.Label(footer, textvariable=self.status, wraplength=850,
                  style='Status.TLabel').pack(fill='x', pady=(0, 8))
        ttk.Button(footer, textvariable=self.apply_launch_label, command=lambda: self.apply(True),
                   style='Accent.TButton').pack(side='right', padx=3)
        ttk.Button(footer, text='Apply settings', command=self.apply).pack(side='right', padx=3)
        ttk.Button(footer, text='Open Roblox', command=self.launch_home).pack(side='right', padx=3)
        ttk.Button(footer, text='Undo last apply', command=self.undo).pack(side='left', padx=3)

        pages = ttk.Frame(body)
        pages.pack(fill='both', expand=True)
        self.pages = {title: ttk.Frame(pages) for title in PAGES}
        play_page, graphics, player_page, input_page, preview = self.pages.values()
        self.section(play_page, 'Join a Roblox game')
        game_row = ttk.Frame(play_page, style='Card.TFrame', padding=(16, 13))
        game_row.pack(fill='x')
        ttk.Label(game_row, text='Game link or place ID', style='Setting.TLabel').pack(anchor='w')
        ttk.Label(game_row, text='Paste the public game link from Roblox, or enter the numeric place ID.',
                  style='Hint.TLabel').pack(anchor='w', pady=(3, 10))
        game_entry = ttk.Entry(game_row, textvariable=self.game_input, style='Game.TEntry')
        game_entry.pack(side='left', fill='x', expand=True)
        ttk.Button(game_row, text='Launch game', command=self.launch,
                   style='Accent.TButton').pack(side='right', padx=(8, 0))
        ttk.Button(game_row, text='Clear', command=lambda: self.game_input.set('')).pack(side='right', padx=(8, 0))
        game_entry.bind('<Return>', lambda _: self.launch())
        self.game_input.trace_add('write', self.update_launch_labels)

        self.section(play_page, 'Performance')
        fast_row = ttk.Frame(play_page, style='Card.TFrame', padding=(16, 12))
        fast_row.pack(fill='x', pady=(0, 4))
        fast_row.columnconfigure(0, weight=1)
        ttk.Label(fast_row, text='Fast Mode on launch', style='Setting.TLabel').grid(row=0, column=0, sticky='w')
        ttk.Label(fast_row, text='Use lower texture and mesh detail, lighter graphics, and no default grass.',
                  style='Hint.TLabel').grid(row=1, column=0, sticky='w', pady=(3, 0))
        ttk.Checkbutton(fast_row, text='Fast Mode on launch', variable=self.fast_mode,
                        command=self.save_fast_mode, style='Switch.TCheckbutton').grid(
            row=0, column=1, rowspan=2, sticky='e', padx=(14, 0))
        detected_row = ttk.Frame(play_page, style='Card.TFrame', padding=(16, 12))
        detected_row.pack(fill='x')
        detected_row.columnconfigure(0, weight=1)
        ttk.Label(detected_row, text='Detected graphics overrides', style='Setting.TLabel').grid(
            row=0, column=0, sticky='w')
        ttk.Label(detected_row, textvariable=self.detected_graphics, style='Hint.TLabel').grid(
            row=1, column=0, sticky='w', pady=(3, 0))
        ttk.Button(detected_row, text='Detect settings', command=self.detect_settings).grid(
            row=0, column=1, rowspan=2, sticky='e', padx=(14, 0))

        toolbar = ttk.Frame(graphics)
        toolbar.pack(fill='x', pady=(0, 13))
        ttk.Button(toolbar, text='Import graphics JSON…', command=self.import_graphics).pack(side='left')
        ttk.Button(toolbar, text='Reset overrides', command=lambda: self.load_flags({})).pack(side='left', padx=8)
        graphics_rows = self.scroll_page(graphics, 'Graphics')
        self.section(graphics_rows, 'Rendering')
        fields = [('Rendering API', (DEFAULT, *RENDERERS)), ('Texture quality', (DEFAULT, '0', '1', '2')),
                  ('MSAA samples', (DEFAULT, '1', '2', '4')), ('Mesh level', (DEFAULT, *map(str, range(10)))),
                  ('Graphics quality override', (DEFAULT, *map(str, range(1, 22))))]
        for label, values in fields:
            self.field(graphics_rows, label, values)
        self.section(graphics_rows, 'Visual effects')
        for label, hint in zip(BOOL_FLAGS, EFFECT_HINTS):
            self.field(graphics_rows, label, hint=hint)

        self.preferences_page(self.scroll_page(player_page, 'Player & audio'), (
            ('Display', ('FPS limit', 'Starting quality', 'Fullscreen', 'Max quality', 'Vignette')),
            ('Audio levels', ('Master volume', 'Studio volume', 'Party voice volume', 'Voice chat volume')),
            ('In-game tools', ('Performance stats', 'VR mode')),
        ))
        self.preferences_page(self.scroll_page(input_page, 'Input & accessibility'), (
            ('Controls', ('Mouse sensitivity', 'Shift lock', 'Invert vertical camera', 'Haptic strength')),
            ('Accessibility', ('Interface transparency', 'Reduce Roblox motion', 'Text size', 'Player list layout')),
        ))
        preview_card = ttk.Frame(preview, style='Card.TFrame', padding=12)
        preview_card.pack(fill='both', expand=True)
        preview_card.columnconfigure(0, weight=1)
        preview_card.rowconfigure(0, weight=1)
        self.preview = tk.Text(preview_card, wrap='word', bg=BACKGROUND, fg=TEXT, font=('Consolas', 10),
                               padx=12, pady=10, borderwidth=0, state='disabled', height=10,
                               selectbackground=ACCENT, selectforeground='#151515')
        self.preview.grid(row=0, column=0, sticky='nsew')
        scrollbar = ttk.Scrollbar(preview_card, orient='vertical', command=self.preview.yview)
        scrollbar.grid(row=0, column=1, sticky='ns')
        self.preview.configure(yscrollcommand=scrollbar.set)
        root.bind('<MouseWheel>', self.scroll_settings, add='+')
        for variable in self.vars.values():
            variable.trace_add('write', self.queue_preview)

        self.perform(self.load_fast_mode)
        self.reconcile_fast_mode()
        player = self.refresh_target()
        if player:
            self.perform(lambda: self.load_flags(self.client.configured_flags(player)))
        self.detect_settings()
        self.show_page('Play')
        game_entry.focus_set()

    def update_launch_labels(self, *_):
        has_game = bool(self.game_input.get().strip())
        self.apply_launch_label.set('Apply and launch game' if has_game else 'Apply and open Roblox')

    def load_fast_mode(self):
        prefs = json_object(existing_bytes(self.client.preferences))
        self.fast_mode.set(prefs.get('fast_mode', True) is not False)

    def save_fast_mode(self):
        try:
            prefs = json_object(existing_bytes(self.client.preferences))
            prefs['fast_mode'] = self.fast_mode.get()
            write_file(self.client.preferences, json_bytes(prefs))
        except (OSError, ValueError) as error:
            self.fast_mode.set(not self.fast_mode.get())
            messagebox.showerror('Launchpad for Roblox', str(error), parent=self.root)

    def detect_settings(self):
        player = self.refresh_target()
        if player is None:
            self.detected_graphics.set('Install the Roblox desktop player to detect its settings.')
            return
        try:
            flags = json_object(existing_bytes(self.client.flag_path(player)))
        except (OSError, ValueError) as error:
            self.detected_graphics.set(f'Could not read the installed client’s overrides. {error}')
            return
        if self.client.fast_session.is_file():
            self.detected_graphics.set('Fast Mode is active. Keep Launchpad open to restore settings when Roblox closes.')
            return
        texture = str(flags.get(TEXTURE[1], ''))
        texture_enabled = str(flags.get(TEXTURE[0], '')).lower() == 'true' and texture.isdecimal()
        grass_disabled = all(str(flags.get(key, '')) == '0' for key in GRASS)
        quality = str(flags.get(QUALITY, ''))
        texture_label = f'level {texture}' if texture_enabled else 'default'
        grass_label = 'off' if grass_disabled else 'default'
        quality_label = quality if quality.isdecimal() else 'default'
        self.detected_graphics.set(f'Texture {texture_label} · Grass {grass_label} · Graphics quality {quality_label}')

    def show_page(self, title):
        if self.current_page == title:
            return
        if self.current_page:
            self.pages[self.current_page].pack_forget()
            self.nav_buttons[self.current_page].configure(style='Nav.TButton')
        self.current_page = title
        self.page_title.set(title)
        self.pages[title].pack(fill='both', expand=True)
        self.nav_buttons[title].configure(style='ActiveNav.TButton')
        if title == 'Write preview':
            self.refresh_preview()

        if self.nav_timer is not None:
            self.root.after_cancel(self.nav_timer)
            self.nav_timer = None
        start, target = self.nav_y, PAGES.index(title) * 44 + 19

        def move(frame, previous):
            progress = min(frame / 10, 1)
            self.nav_y = start + (target - start) * (1 - (1 - progress) ** 3)
            self.nav_rail.delete('indicator')
            if progress < 1:
                self.nav_rail.create_line(5, previous, 5, self.nav_y, width=7,
                                          fill='#252525', capstyle='round', tags='indicator')
                trail = (previous + self.nav_y) / 2
                self.nav_rail.create_line(5, trail, 5, self.nav_y, width=5,
                                          fill='#474747', capstyle='round', tags='indicator')
            self.nav_rail.create_line(5, self.nav_y - 10, 5, self.nav_y + 10, width=2,
                                      fill=ACCENT, capstyle='round', tags='indicator')
            self.nav_timer = self.root.after(14, move, frame + 1, self.nav_y) if progress < 1 else None

        move(1 if self.animate and start else 10, start)

    def queue_preview(self, *_):
        if self.current_page == 'Write preview' and self.preview_timer is None:
            self.preview_timer = self.root.after_idle(self.refresh_preview)

    def scroll_page(self, page, title):
        canvas = tk.Canvas(page, background=BACKGROUND, highlightthickness=0, yscrollincrement=20)
        scrollbar = ttk.Scrollbar(page, orient='vertical', command=canvas.yview)
        scrollbar.pack(side='right', fill='y', padx=(7, 0))
        canvas.pack(side='left', fill='both', expand=True)
        canvas.configure(yscrollcommand=scrollbar.set)
        contents = ttk.Frame(canvas)
        item = canvas.create_window((0, 0), window=contents, anchor='nw')
        canvas.bind('<Configure>', lambda event: canvas.itemconfigure(item, width=event.width))
        contents.bind('<Configure>', lambda _: canvas.configure(scrollregion=canvas.bbox(item)))
        self.scrollers[title] = canvas
        return contents

    def scroll_settings(self, event):
        canvas = self.scrollers.get(self.current_page)
        if canvas and (event.widget == canvas or str(event.widget).startswith(f'{canvas}.')):
            canvas.yview_scroll(-3 if event.delta > 0 else 3, 'units')
            return 'break'

    def show_focused_setting(self, row):
        canvas = self.scrollers[self.current_page]
        top = row.winfo_y()
        view_top = canvas.canvasy(0)
        view_height = canvas.winfo_height()
        if top < view_top:
            canvas.yview_moveto(top / row.master.winfo_height())
        elif top + row.winfo_height() > view_top + view_height:
            canvas.yview_moveto((top + row.winfo_height() - view_height + 20) / row.master.winfo_height())

    def section(self, parent, title):
        ttk.Label(parent, text=title, style='Section.TLabel').pack(anchor='w', pady=(8, 8))

    def preferences_page(self, page, groups):
        for title, labels in groups:
            self.section(page, title)
            for label in labels:
                choices = PERCENT_OPTIONS if label in PERCENT_FIELDS else FIELD_CHOICES.get(label, ('On', 'Off'))
                self.field(page, label, (KEEP, *choices),
                           editable=label in PERCENT_FIELDS or label in ('FPS limit', 'Mouse sensitivity'))

    def switch_image(self, selected):
        picture = tk.PhotoImage(width=44, height=20, master=self.root)
        track = ACCENT if selected else '#3d3d3d'
        knob = '#222222' if selected else '#bbbbbb'
        center = 25 if selected else 10
        spans = (5, 3, 2, 1, 1, 0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 2, 3, 5)
        for y, inset in enumerate(spans, start=1):
            picture.put(track, to=(inset, y, 35 - inset, y + 1))
        for y, radius in enumerate((2, 4, 5, 6, 6, 6, 6, 6, 5, 4, 2), start=5):
            picture.put(knob, to=(center - radius, y, center + radius + 1, y + 1))
        return picture

    def field(self, parent, label, values=None, editable=False, hint=None):
        row = ttk.Frame(parent, style='Card.TFrame', padding=(14, 8))
        row.pack(fill='x', pady=(0, 4))
        row.columnconfigure(0, weight=1)
        ttk.Label(row, text=label, style='Setting.TLabel').grid(row=0, column=0, sticky='w')
        ttk.Label(row, text=hint if hint is not None else SETTING_HINTS[label], style='Hint.TLabel').grid(
            row=1, column=0, sticky='w', pady=(2, 0))

        if values is None:
            variable = self.vars[label] = tk.BooleanVar()
            control = ttk.Checkbutton(row, text=label, variable=variable, style='Switch.TCheckbutton')
        else:
            variable = self.vars[label] = tk.StringVar(value=values[0])
            control = ttk.Combobox(row, textvariable=variable, values=values, width=23,
                                   state='normal' if editable else 'readonly')
        control.grid(row=0, column=1, rowspan=2, sticky='e', padx=(18, 0))
        control.bind('<FocusIn>', lambda _: self.show_focused_setting(row), add='+')
        control.bind('<MouseWheel>', self.scroll_settings)

    def refresh_target(self):
        player = self.client.player()
        self.target_label.set(f'Desktop client  /  {player.parent.name}' if player else 'Desktop client unavailable')
        return player

    def flags(self):
        values = {label: variable.get() for label, variable in self.vars.items()}
        flags = {}
        for label, keys in BOOL_FLAGS.items():
            if values[label]:
                flag_value = '0' if keys == GRASS else 'False' if label.startswith('Alt+Enter') else 'True'
                flags.update(dict.fromkeys(keys, flag_value))
        renderer = RENDERERS.get(values['Rendering API'])
        if renderer:
            flags[renderer] = 'True'
        if values['Texture quality'] != DEFAULT:
            flags.update({TEXTURE[0]: 'True', TEXTURE[1]: values['Texture quality']})
        if values['Mesh level'] != DEFAULT:
            level = int(values['Mesh level'])
            flags.update({key: str(distance * level // 9)
                          for key, distance in zip(MESH, (2000, 1500, 1000, 500))})
        for label, key in [('MSAA samples', MSAA), ('Graphics quality override', QUALITY)]:
            if values[label] != DEFAULT:
                flags[key] = values[label]
        return flags

    def load_flags(self, flags):
        def value(key):
            return str(flags.get(key, '')).lower()

        for label, keys in BOOL_FLAGS.items():
            expected = '0' if keys == GRASS else 'false' if label.startswith('Alt+Enter') else 'true'
            self.vars[label].set(all(value(key) == expected for key in keys))
        self.vars['Rendering API'].set(next((name for name, key in RENDERERS.items() if value(key) == 'true'), DEFAULT))
        level = value(MESH[0])
        self.vars['Mesh level'].set(str(min(9, round(int(level) * 9 / 2000))) if level.isdigit() else DEFAULT)
        texture = value(TEXTURE[1]) if value(TEXTURE[0]) == 'true' else ''
        self.vars['Texture quality'].set(texture if texture in ('0', '1', '2') else DEFAULT)
        msaa = value(MSAA)
        self.vars['MSAA samples'].set(msaa if msaa in ('1', '2', '4') else DEFAULT)
        quality = value(QUALITY)
        self.vars['Graphics quality override'].set(quality if quality in map(str, range(1, 22)) else DEFAULT)

    def global_updates(self):
        output = {}
        for label, key in GLOBAL_FIELDS.items():
            value = self.vars[label].get().strip()
            if value == KEEP:
                continue
            if label == 'FPS limit':
                try:
                    number = int(value)
                except ValueError:
                    raise ValueError('Enter a positive FPS limit or −1 for the client default.') from None
                if number != -1 and not 1 <= number <= 2147483647:
                    raise ValueError('Enter a positive FPS limit or −1 for the client default.')
                value = str(number)
            elif label in PERCENT_FIELDS:
                try:
                    percent = float(value.removesuffix('%'))
                except ValueError:
                    raise ValueError(f'Enter a percentage from 0% to 100% for {label.lower()}.') from None
                if not 0 <= percent <= 100:
                    raise ValueError(f'Enter a percentage from 0% to 100% for {label.lower()}.')
                value = format(percent / 100, '.9g')
            elif label == 'Mouse sensitivity':
                try:
                    number = float(value)
                except ValueError:
                    raise ValueError('Enter a number of 0 or higher for mouse sensitivity.') from None
                if not math.isfinite(number) or not 0 <= number <= 3.402823466e38:
                    raise ValueError('Mouse sensitivity must be a finite, nonnegative number Roblox can store.')
                value = format(number, '.9g')
            elif label == 'Shift lock':
                value = '1' if value == 'On' else '0'
            elif label == 'Text size':
                value = str(FIELD_CHOICES[label].index(value) + 1)
            elif label == 'Player list layout':
                value = str(FIELD_CHOICES[label].index(value))
            if key[0] == 'bool':
                value = 'true' if value == 'On' else 'false'
            output[key] = value
            if label == 'Vignette':
                output[('bool', 'VignetteEnabledCustomOption')] = value
        return output

    def refresh_preview(self):
        if self.preview_timer is not None:
            self.root.after_cancel(self.preview_timer)
            self.preview_timer = None
        try:
            flags = self.flags()
            player = self.client.player()
            existing = self.client.configured_flags(player) if player else {}
            removed = sorted((existing.keys() & MANAGED) - flags.keys())
            updates = {name: value for (_, name), value in self.global_updates().items()}
            content = (f'{FLAG_PATH.name}\n{json_bytes(flags).decode()}\n'
                       f'Remove existing overrides: {", ".join(removed) or "none"}\n\n'
                       f'{GLOBAL_PATH.name}\n{json_bytes(updates).decode()}')
            if self.fast_mode.get():
                content += f'\nFast Mode on launch (temporary)\n{json_bytes(fast_mode_profile(existing)).decode()}'
        except (ValueError, OSError) as error:
            content = str(error)
        self.preview.configure(state='normal')
        self.preview.delete('1.0', 'end')
        self.preview.insert('1.0', content)
        self.preview.configure(state='disabled')

    def perform(self, action):
        try:
            action()
        except (OSError, ValueError, KeyError, ET.ParseError, subprocess.SubprocessError) as error:
            messagebox.showerror('Launchpad for Roblox', str(error), parent=self.root)

    def import_graphics(self):
        def action():
            selected = filedialog.askopenfilename(parent=self.root, title='Import Roblox graphics settings',
                                                  filetypes=[('JSON settings', '*.json')])
            if not selected:
                return
            source = Path(selected)
            self.load_flags(json_object(source.read_bytes()))
            self.status.set('Graphics imported. Select Apply settings to save them to Roblox.')
        self.perform(action)

    def open_folder(self):
        self.perform(lambda: os.startfile(self.client.directory))

    def require_player(self, *, closed=True):
        player = self.refresh_target()
        if player is None:
            raise ValueError('Install the Roblox desktop player to use Launchpad.')
        if closed and roblox_is_running():
            raise ValueError('Close the running Roblox player first.')
        return player

    def apply(self, launch=False):
        def action():
            place_id = self.requested_game() if launch else None
            player = self.require_player()
            self.client.restore_fast_mode()
            count = self.client.apply(player, self.flags(), self.global_updates())
            self.status.set(f'Updated {count} Roblox settings file(s).' if count else 'These settings are already applied.')
            self.refresh_preview()
            self.detect_settings()
            if launch:
                self.start_player(player, place_id, self.fast_mode.get())
        self.perform(action)

    def requested_game(self):
        value = self.game_input.get().strip()
        return game_place_id(value) if value else None

    def start_player(self, player, place_id=None, fast=False):
        temporary = self.client.start_fast_mode(player) if fast else False
        argument = f'roblox://experiences/start?placeId={place_id}' if place_id else '--app'
        try:
            process = subprocess.Popen([str(player), argument], cwd=player.parent)
        except OSError:
            if temporary:
                self.client.restore_fast_mode()
            raise
        if temporary:
            self.fast_process = process
            self.schedule_fast_cleanup()
        if fast:
            self.detect_settings()
            self.status.set(f'Launching place {place_id} with Fast Mode.' if place_id else 'Opening Roblox with Fast Mode.')
        else:
            self.status.set(f'Sent place {place_id} to Roblox.' if place_id else 'Opened the Roblox desktop player.')

    def schedule_fast_cleanup(self):
        if self.fast_timer is None:
            self.fast_timer = self.root.after(3000, self.reconcile_fast_mode)

    def reconcile_fast_mode(self):
        self.fast_timer = None
        if not self.client.fast_session.is_file():
            self.fast_process = None
            return
        try:
            if (self.fast_process is not None and self.fast_process.poll() is None) or roblox_is_running():
                self.schedule_fast_cleanup()
                return
            if self.client.restore_fast_mode():
                self.status.set('Roblox closed. Previous graphics settings restored.')
                self.detect_settings()
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
            self.status.set(f'Could not restore Fast Mode settings. {error}')
        self.fast_process = None

    def launch_client(self, place_id=None):
        fast = self.fast_mode.get()
        needs_closed = fast or place_id is None
        player = self.require_player(closed=needs_closed)
        if needs_closed or (self.client.fast_session.is_file() and not roblox_is_running()):
            self.client.restore_fast_mode()
        self.start_player(player, place_id, fast)

    def launch(self):
        self.perform(lambda: self.launch_client(game_place_id(self.game_input.get())))

    def launch_home(self):
        self.perform(self.launch_client)

    def undo(self):
        def action():
            if roblox_is_running():
                raise ValueError('Close the running Roblox player first.')
            self.client.restore_fast_mode()
            count = self.client.undo()
            self.status.set(f'Restored {count} Roblox settings file(s).' if count else 'There are no changes to undo.')
            player = self.refresh_target()
            if player:
                self.load_flags(json_object(existing_bytes(player.parent / FLAG_PATH)))
            for label in GLOBAL_FIELDS:
                self.vars[label].set(KEEP)
            self.refresh_preview()
            self.detect_settings()
        self.perform(action)


if __name__ == '__main__':
    # Keep a single editor open so Apply and Undo share one backup history.
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
    kernel.CreateMutexW.restype = ctypes.c_void_p
    handle = kernel.CreateMutexW(None, False, 'Local\\LaunchpadForRoblox')
    if handle and ctypes.get_last_error() != 183:
        kernel.CloseHandle.argtypes = [ctypes.c_void_p]
        try:
            window = tk.Tk()
            Launchpad(window)
            window.update_idletasks()
            kernel_dwm = ctypes.WinDLL('dwmapi')
            user32 = ctypes.WinDLL('user32')
            user32.GetParent.argtypes = [ctypes.c_void_p]
            user32.GetParent.restype = ctypes.c_void_p
            kernel_dwm.DwmSetWindowAttribute.argtypes = [ctypes.c_void_p, ctypes.c_uint,
                                                        ctypes.c_void_p, ctypes.c_uint]
            dark_title = ctypes.c_int(1)
            kernel_dwm.DwmSetWindowAttribute(user32.GetParent(window.winfo_id()), 20,
                                             ctypes.byref(dark_title), ctypes.sizeof(dark_title))
            window.mainloop()
        finally:
            kernel.CloseHandle(handle)
