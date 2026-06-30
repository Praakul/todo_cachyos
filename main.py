import os
import re
import subprocess
import sys
import json
import datetime

import gi
gi.require_version('Gtk', '3.0')

try:
    gi.require_version('GtkLayerShell', '0.1')
except ValueError:
    print("Error: GtkLayerShell is not installed.", file=sys.stderr)
    print("Please install it. On CachyOS/Arch, run: sudo pacman -S gtk-layer-shell", file=sys.stderr)
    sys.exit(1)

from gi.repository import Gtk, GtkLayerShell, GLib, Gdk

TODO_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'todo.md')
DAILY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'daily.md')
CSS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'style.css')
CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config.json')

# ==========================================
# CONFIGURATION
# ==========================================
CONFIG = {
    # Editor command. The file path will be appended.
    # For VS Code: ['code']
    # For LazyVim in Alacritty: ['alacritty', '-e', 'nvim']
    'EDITOR_CMD': ['code'],

    # Default position (overridden by config.json if moved)
    'MARGIN_TOP': 60,
    'MARGIN_LEFT': 60,
    'MARGIN_RIGHT': 60,
    'MARGIN_BOTTOM': 60,

    # Widget Width (in pixels)
    'WIDTH': 380,
    'MAX_HEIGHT': 800, # Maximum height before scrolling
}
# ==========================================

def load_config():
    config = CONFIG.copy()
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, 'r') as f:
                config.update(json.load(f))
        except:
            pass
    return config

def save_config(margin_top, margin_left, margin_right, margin_bottom):
    with open(CONFIG_FILE, 'w') as f:
        json.dump({'MARGIN_TOP': margin_top, 'MARGIN_LEFT': margin_left, 'MARGIN_RIGHT': margin_right, 'MARGIN_BOTTOM': margin_bottom}, f)


class TodoWidget(Gtk.Window):
    def __init__(self, todo_file, align_right=False, title="Tasks", target_file_for_move=None):
        super().__init__()
        
        self.todo_file = todo_file
        self.align_right = align_right
        self.target_file_for_move = target_file_for_move
        
        # Setup Layer Shell for Wayland Desktop Widget
        GtkLayerShell.init_for_window(self)
        GtkLayerShell.set_layer(self, GtkLayerShell.Layer.BOTTOM) # Desktop wallpaper layer
        if hasattr(GtkLayerShell, 'KeyboardMode'):
            GtkLayerShell.set_keyboard_mode(self, GtkLayerShell.KeyboardMode.ON_DEMAND)
        else:
            GtkLayerShell.set_keyboard_interactivity(self, True)
            
        GtkLayerShell.set_namespace(self, "todo-right" if self.align_right else "todo-left")
        self.set_title(title)
        
        # Enforce RGBA visual for true transparency
        screen = self.get_screen()
        visual = screen.get_rgba_visual()
        if visual is not None and screen.is_composited():
            self.set_visual(visual)
        self.set_app_paintable(True)
        
        # Anchors
        GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.TOP, True)
        GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.BOTTOM, True)
        if self.align_right:
            GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.RIGHT, True)
            GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.LEFT, False)
        else:
            GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.LEFT, True)
            GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.RIGHT, False)
        
        saved_config = load_config()
        self.margin_top = saved_config.get('MARGIN_TOP', CONFIG['MARGIN_TOP'])
        self.margin_bottom = saved_config.get('MARGIN_BOTTOM', CONFIG['MARGIN_BOTTOM'])
        if self.align_right:
            self.margin_side = saved_config.get('MARGIN_RIGHT', CONFIG['MARGIN_RIGHT'])
        else:
            self.margin_side = saved_config.get('MARGIN_LEFT', CONFIG['MARGIN_LEFT'])
        
        # Margins
        GtkLayerShell.set_margin(self, GtkLayerShell.Edge.TOP, self.margin_top)
        GtkLayerShell.set_margin(self, GtkLayerShell.Edge.BOTTOM, self.margin_bottom)
        if self.align_right:
            GtkLayerShell.set_margin(self, GtkLayerShell.Edge.RIGHT, self.margin_side)
            GtkLayerShell.set_margin(self, GtkLayerShell.Edge.LEFT, 0)
        else:
            GtkLayerShell.set_margin(self, GtkLayerShell.Edge.LEFT, self.margin_side)
            GtkLayerShell.set_margin(self, GtkLayerShell.Edge.RIGHT, 0)
        
        self.set_size_request(CONFIG['WIDTH'], -1)
        
        # Main container
        self.main_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.add(self.main_box)
        
        # Header Box
        self.header_event_box = Gtk.EventBox()
        self.header_event_box.get_style_context().add_class("main-header")
        self.header_event_box.connect("enter-notify-event", self.on_enter_notify)
        self.header_event_box.connect("leave-notify-event", self.on_leave_notify)
        
        self.header_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        self.header_box.set_margin_bottom(8)
        self.header_event_box.add(self.header_box)
        self.main_box.pack_start(self.header_event_box, False, False, 0)
        
        # Header contents
        header = Gtk.Label(label=title)
        header.set_name("header")
        header.set_halign(Gtk.Align.START)
        
        add_sec_btn = Gtk.Button(label="+")
        add_sec_btn.get_style_context().add_class("add-btn")
        add_sec_btn.set_valign(Gtk.Align.CENTER)
        add_sec_btn.connect("clicked", lambda btn: self.on_add_section_clicked())
        
        self.filter_switch = Gtk.Switch()
        self.filter_switch.set_valign(Gtk.Align.CENTER)
        self.filter_switch.get_style_context().add_class("filter-switch")
        self.filter_switch.connect("notify::active", lambda switch, gparam: self.set_filter("done" if switch.get_active() else "pending"))
        
        edit_btn = Gtk.Button()
        edit_btn.set_label("✎")
        edit_btn.set_name("edit-btn")
        edit_btn.set_valign(Gtk.Align.CENTER)
        edit_btn.connect("clicked", lambda w: subprocess.Popen(CONFIG['EDITOR_CMD'] + [self.todo_file]))
        
        spacer = Gtk.Box()
        self.header_box.pack_start(header, False, False, 0)
        self.header_box.pack_start(add_sec_btn, False, False, 0)
        self.header_box.pack_start(self.filter_switch, False, False, 0)
        self.header_box.pack_start(spacer, True, True, 0)
        self.header_box.pack_end(edit_btn, False, False, 8)
        
        # Scrolled window for tasks
        self.scrolled_window = Gtk.ScrolledWindow()
        self.scrolled_window.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        # Ensure scrollbar is shown when needed and widget expands
        self.scrolled_window.set_vexpand(True)
        
        self.tasks_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.scrolled_window.add(self.tasks_box)
        self.main_box.pack_start(self.scrolled_window, True, True, 0)
        
        # Apply CSS
        self.apply_css()
        
        self.last_mtime = 0
        self.last_css_mtime = 0
        self.expanded_states = {} # Store which sections are expanded
        self.current_filter = "pending" # Add this
        
        self.last_reset_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), f'.last_reset_{os.path.basename(self.todo_file)}')
        self.last_reset_date = None
        if os.path.exists(self.last_reset_file):
            try:
                with open(self.last_reset_file, 'r') as f:
                    self.last_reset_date = f.read().strip()
            except:
                pass
                
        self.update_tasks()
        
        # Check for file changes every 1 second
        GLib.timeout_add_seconds(1, self.check_file)

    def check_daily_reset(self):
        logical_date = str((datetime.datetime.now() - datetime.timedelta(hours=3)).date())
        
        if self.last_reset_date != logical_date:
            self.reset_daily_ritual()
            self.last_reset_date = logical_date
            try:
                with open(self.last_reset_file, 'w') as f:
                    f.write(logical_date)
            except:
                pass

    def reset_daily_ritual(self):
        if not os.path.exists(self.todo_file): return
        
        with open(self.todo_file, 'r') as f:
            lines = f.readlines()
            
        in_daily_ritual = False
        modified = False
        
        for i, line in enumerate(lines):
            if line.strip().startswith('#'):
                if 'Daily Ritual' in line:
                    in_daily_ritual = True
                else:
                    in_daily_ritual = False
                    
            if in_daily_ritual and line.strip().startswith('- ['):
                if re.search(r'- \[[xX]\]', line):
                    lines[i] = re.sub(r'- \[[xX]\]', '- [ ]', line)
                    modified = True
                    
        if modified:
            with open(self.todo_file, 'w') as f:
                f.writelines(lines)
            self.last_mtime = os.path.getmtime(self.todo_file)
            self.update_tasks()

    def apply_css(self):
        if not hasattr(self, 'css_provider'):
            self.css_provider = Gtk.CssProvider()
            Gtk.StyleContext.add_provider_for_screen(
                Gdk.Screen.get_default(),
                self.css_provider,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )
        try:
            self.css_provider.load_from_path(CSS_FILE)
        except Exception as e:
            print(f"Failed to load CSS: {e}", file=sys.stderr)

    def check_file(self):
        self.check_daily_reset()
        
        # 1. Check for Config changes
        new_config = load_config()
        if new_config.get('MARGIN_TOP') != self.margin_top:
            self.margin_top = new_config.get('MARGIN_TOP', self.margin_top)
            GtkLayerShell.set_margin(self, GtkLayerShell.Edge.TOP, self.margin_top)
        if new_config.get('MARGIN_BOTTOM') != self.margin_bottom:
            self.margin_bottom = new_config.get('MARGIN_BOTTOM', self.margin_bottom)
            GtkLayerShell.set_margin(self, GtkLayerShell.Edge.BOTTOM, self.margin_bottom)
            
        if self.align_right:
            if new_config.get('MARGIN_RIGHT') != self.margin_side:
                self.margin_side = new_config.get('MARGIN_RIGHT', self.margin_side)
                GtkLayerShell.set_margin(self, GtkLayerShell.Edge.RIGHT, self.margin_side)
        else:
            if new_config.get('MARGIN_LEFT') != self.margin_side:
                self.margin_side = new_config.get('MARGIN_LEFT', self.margin_side)
                GtkLayerShell.set_margin(self, GtkLayerShell.Edge.LEFT, self.margin_side)

        # 2. Check for CSS changes
        if os.path.exists(CSS_FILE):
            current_css_mtime = os.path.getmtime(CSS_FILE)
            if current_css_mtime > getattr(self, 'last_css_mtime', 0):
                self.last_css_mtime = current_css_mtime
                self.apply_css()

        # 3. Check for Todo.md changes
        if not os.path.exists(self.todo_file):
            return True
            
        current_mtime = os.path.getmtime(self.todo_file)
        if current_mtime > self.last_mtime:
            self.last_mtime = current_mtime
            self.update_tasks()
        return True
        
    def write_task_toggle(self, line_idx, is_done):
        if not os.path.exists(self.todo_file): return
        
        with open(self.todo_file, 'r') as f:
            lines = f.readlines()
            
        if line_idx < len(lines):
            line = lines[line_idx]
            if is_done:
                lines[line_idx] = line.replace('[ ]', '[x]', 1)
            else:
                lines[line_idx] = line.replace('[x]', '[ ]', 1).replace('[X]', '[ ]', 1)
                
        with open(self.todo_file, 'w') as f:
            f.writelines(lines)
            
        # Manually trigger update for instant feedback
        self.last_mtime = os.path.getmtime(self.todo_file)
        self.update_tasks()

    def move_task(self, line_idx, target_file):
        if not os.path.exists(self.todo_file): return
        
        with open(self.todo_file, 'r') as f:
            lines = f.readlines()
            
        if line_idx >= len(lines): return
        
        heading_line = "# DO THIS"
        for i in range(line_idx - 1, -1, -1):
            if lines[i].strip().startswith('#'):
                heading_line = lines[i].strip()
                break
                
        task_line = lines.pop(line_idx)
        if not task_line.endswith('\n'):
            task_line += '\n'
            
        with open(self.todo_file, 'w') as f:
            f.writelines(lines)
            
        self.last_mtime = os.path.getmtime(self.todo_file)
        self.update_tasks()
        
        if os.path.exists(target_file):
            with open(target_file, 'r') as f:
                target_lines = f.readlines()
        else:
            target_lines = []
            
        insert_idx = -1
        for i, line in enumerate(target_lines):
            if line.strip() == heading_line:
                insert_idx = i + 1
                break
                
        if insert_idx != -1:
            target_lines.insert(insert_idx, task_line)
        else:
            append_idx = len(target_lines)
            for i, line in enumerate(target_lines):
                if line.strip().lower() == '# daily ritual':
                    append_idx = i
                    break
                    
            if append_idx == len(target_lines):
                if target_lines and target_lines[-1].strip() != '':
                    target_lines.append('\n')
                target_lines.append(heading_line + '\n')
                target_lines.append(task_line)
            else:
                target_lines.insert(append_idx, heading_line + '\n')
                target_lines.insert(append_idx + 1, task_line)
                target_lines.insert(append_idx + 2, '\n')
                
        with open(target_file, 'w') as f:
            f.writelines(target_lines)

    def on_entry_key_press(self, widget, event):
        if event.keyval == Gdk.KEY_Escape:
            widget.destroy()
            return True
        return False

    def on_enter_notify(self, widget, event):
        widget.get_style_context().add_class("hovered")
        return False
        
    def on_leave_notify(self, widget, event):
        if event.detail == Gdk.NotifyType.INFERIOR:
            return False
        widget.get_style_context().remove_class("hovered")
        return False

    def on_add_task_clicked(self, section_name, vbox, expander=None):
        if expander:
            expander.set_expanded(True)
        for child in vbox.get_children():
            if type(child) == Gtk.Entry:
                return
        entry = Gtk.Entry()
        entry.set_placeholder_text("New task...")
        entry.connect("activate", lambda e: self.submit_new_task(e, section_name))
        entry.connect("key-press-event", self.on_entry_key_press)
        vbox.pack_start(entry, False, False, 0)
        vbox.reorder_child(entry, 0)
        entry.show()
        entry.grab_focus()

    def submit_new_task(self, entry, section_name):
        text = entry.get_text().strip()
        if text:
            self.append_task_to_section(section_name, text)
        entry.destroy()
            
    def append_task_to_section(self, section_name, text):
        if not os.path.exists(self.todo_file): return
        with open(self.todo_file, 'r') as f:
            lines = f.readlines()
            
        insert_idx = len(lines)
        if section_name is None:
            insert_idx = 0
            for i, line in enumerate(lines):
                if line.strip().startswith('#'):
                    insert_idx = i
                    break
                elif line.strip() != '':
                    insert_idx = i + 1
        else:
            in_section = False
            for i, line in enumerate(lines):
                sec_match = re.match(r'^#\s+(.*)', line.strip())
                if sec_match and sec_match.group(1).strip() == section_name:
                    in_section = True
                    insert_idx = i + 1
                    continue
                if in_section:
                    if line.strip().startswith('#'):
                        insert_idx = i
                        break
                    elif line.strip() != '':
                        insert_idx = i + 1
                        
        if not text.startswith('- [ ] ') and not text.startswith('- [x] ') and not text.startswith('- [X] '):
            text = f"- [ ] {text}"
            
        if not text.endswith('\n'):
            text += '\n'
            
        lines.insert(insert_idx, text)
        with open(self.todo_file, 'w') as f:
            f.writelines(lines)
            
        self.last_mtime = os.path.getmtime(self.todo_file)
        self.update_tasks()

    def on_add_section_clicked(self):
        for child in self.main_box.get_children():
            if type(child) == Gtk.Entry:
                return
        entry = Gtk.Entry()
        entry.set_placeholder_text("New section...")
        entry.connect("activate", self.submit_new_section_name)
        entry.connect("key-press-event", self.on_entry_key_press)
        self.main_box.pack_start(entry, False, False, 0)
        self.main_box.reorder_child(entry, 1)
        entry.show()
        entry.grab_focus()

    def submit_new_section_name(self, entry):
        section_name = entry.get_text().strip()
        if not section_name:
            entry.destroy()
            return
            
        if section_name.startswith('# '):
            section_name = section_name[2:].strip()
            
        entry.destroy()
        
        new_entry = Gtk.Entry()
        new_entry.set_placeholder_text(f"Task for {section_name}...")
        new_entry.connect("activate", lambda e: self.submit_new_section_and_task(e, section_name))
        new_entry.connect("key-press-event", self.on_entry_key_press)
        
        self.main_box.pack_start(new_entry, False, False, 0)
        self.main_box.reorder_child(new_entry, 1)
        new_entry.show()
        new_entry.grab_focus()

    def submit_new_section_and_task(self, entry, section_name):
        task_text = entry.get_text().strip()
        if task_text:
            text = f"\n# {section_name}\n- [ ] {task_text}\n"
            with open(self.todo_file, 'a') as f:
                f.write(text)
            self.last_mtime = os.path.getmtime(self.todo_file)
            self.update_tasks()
        entry.destroy()

    def set_filter(self, filter_state):
        self.current_filter = filter_state
        self.update_tasks()

    def update_tasks(self):
        # Save expander states before clearing
        for child in self.tasks_box.get_children():
            if type(child) == Gtk.Expander:
                self.expanded_states[child.get_label()] = child.get_expanded()
            self.tasks_box.remove(child)
            
        # Update switch state without triggering signal if it matches
        if (self.current_filter == "done") != self.filter_switch.get_active():
            self.filter_switch.set_active(self.current_filter == "done")
        
        if not os.path.exists(self.todo_file):
            lbl = Gtk.Label(label=f"No {os.path.basename(self.todo_file)} found.")
            lbl.set_halign(Gtk.Align.START)
            self.tasks_box.pack_start(lbl, False, False, 0)
            self.show_all()
            return

        with open(self.todo_file, 'r') as f:
            lines = f.readlines()
            
        # Parse into sections
        sections = []
        current_section = {"name": None, "tasks": []}
        
        for idx, line in enumerate(lines):
            line_str = line.strip()
            
            # Check for section heading
            sec_match = re.match(r'^#\s+(.*)', line_str)
            if sec_match:
                if len(current_section["tasks"]) > 0 or current_section["name"] is not None:
                    sections.append(current_section)
                current_section = {"name": sec_match.group(1), "tasks": []}
                continue
                
            # Check for tasks
            match = re.match(r'^- \[([ xX])\] (.*)', line_str)
            if match:
                is_done = match.group(1).lower() == 'x'
                text = match.group(2)
                current_section["tasks"].append((idx, text, is_done))
                
        # Append the last section
        if len(current_section["tasks"]) > 0 or current_section["name"] is not None:
            sections.append(current_section)
            
        # Render sections and tasks
        for sec in sections:
            filtered_tasks = []
            for task in sec["tasks"]:
                idx, text, is_done = task
                if self.current_filter == "pending" and not is_done:
                    filtered_tasks.append(task)
                elif self.current_filter == "done" and is_done:
                    filtered_tasks.append(task)
                    
            if not filtered_tasks:
                continue # Skip section if no tasks match the filter
                
            vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            vbox.set_margin_start(8)
            vbox.set_margin_top(8)
            
            if sec["name"]:
                section_event_box = Gtk.EventBox()
                section_event_box.get_style_context().add_class("section-header")
                section_event_box.connect("enter-notify-event", self.on_enter_notify)
                section_event_box.connect("leave-notify-event", self.on_leave_notify)
                
                is_expanded = True
                if sec["name"] in self.expanded_states:
                    is_expanded = self.expanded_states[sec["name"]]
                else:
                    if self.align_right:
                        is_expanded = True
                    else:
                        is_expanded = (sec["name"].strip().lower() == "target companies")
                
                header_hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                header_hbox.get_style_context().add_class("section-expander")
                
                title_eb = Gtk.EventBox()
                title_hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
                title_lbl = Gtk.Label(label=sec["name"])
                title_hbox.pack_start(title_lbl, False, False, 0)
                title_eb.add(title_hbox)
                
                add_task_btn = Gtk.Button(label="+")
                add_task_btn.get_style_context().add_class("add-btn")
                add_task_btn.set_valign(Gtk.Align.CENTER)
                
                header_hbox.pack_start(title_eb, False, False, 0)
                header_hbox.pack_start(add_task_btn, False, False, 0)
                section_event_box.add(header_hbox)
                
                revealer = Gtk.Revealer()
                revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN)
                revealer.set_transition_duration(150)
                revealer.add(vbox)
                revealer.set_reveal_child(is_expanded)
                
                def on_title_clicked(eb, event, r=revealer, s=sec["name"]):
                    if event.type == Gdk.EventType.BUTTON_PRESS:
                        is_vis = r.get_reveal_child()
                        r.set_reveal_child(not is_vis)
                        self.expanded_states[s] = not is_vis
                    return True
                    
                title_eb.connect("button-press-event", on_title_clicked)
                
                def on_add_clicked(btn, s=sec["name"], v=vbox, r=revealer):
                    r.set_reveal_child(True)
                    self.expanded_states[s] = True
                    
                    class FakeExpander:
                        def set_expanded(self, val): pass
                    self.on_add_task_clicked(s, v, FakeExpander())
                    
                add_task_btn.connect("clicked", on_add_clicked)
                
                container_vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
                container_vbox.pack_start(section_event_box, False, False, 0)
                container_vbox.pack_start(revealer, False, False, 0)
                
                self.tasks_box.pack_start(container_vbox, False, False, 0)
            else:
                self.tasks_box.pack_start(vbox, False, False, 0)
                
            for task in filtered_tasks:
                idx, text, is_done = task
                
                task_event_box = Gtk.EventBox()
                task_event_box.get_style_context().add_class("task-box")
                task_event_box.connect("enter-notify-event", self.on_enter_notify)
                task_event_box.connect("leave-notify-event", self.on_leave_notify)
                if is_done:
                    task_event_box.get_style_context().add_class("task-box-done")
                
                hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                task_event_box.add(hbox)
                
                check = Gtk.CheckButton()
                check.set_active(is_done)
                check.connect("toggled", lambda btn, l_idx=idx: self.write_task_toggle(l_idx, btn.get_active()))
                
                task_lbl = Gtk.Label()
                escaped_text = GLib.markup_escape_text(text)
                markup_text = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', r'<a href="\2">\1</a>', escaped_text)
                task_lbl.set_markup(markup_text)
                
                task_lbl.set_halign(Gtk.Align.START)
                task_lbl.set_xalign(0)
                task_lbl.set_line_wrap(True)
                task_lbl.set_justify(Gtk.Justification.LEFT)
                task_lbl.get_style_context().add_class("task-label")
                if is_done:
                    task_lbl.get_style_context().add_class("done")
                
                hbox.pack_start(check, False, False, 0)
                hbox.pack_start(task_lbl, False, False, 0)
                
                if self.target_file_for_move:
                    move_btn = Gtk.Button()
                    move_btn.set_label("←" if self.align_right else "→")
                    move_btn.set_valign(Gtk.Align.CENTER)
                    move_btn.get_style_context().add_class("move-btn")
                    move_btn.connect("clicked", lambda btn, l_idx=idx: self.move_task(l_idx, self.target_file_for_move))
                    hbox.pack_start(move_btn, False, False, 8)
                    
                vbox.pack_start(task_event_box, False, False, 0)

        self.show_all()

def main():
    app1 = TodoWidget(todo_file=TODO_FILE, align_right=False, title="ToDo", target_file_for_move=DAILY_FILE)
    app2 = TodoWidget(todo_file=DAILY_FILE, align_right=True, title="Current/Priority", target_file_for_move=TODO_FILE)
    app1.show_all()
    app2.show_all()
    app1.connect("destroy", Gtk.main_quit)
    app2.connect("destroy", Gtk.main_quit)
    Gtk.main()

if __name__ == '__main__':
    main()
