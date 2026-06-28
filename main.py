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
CSS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'style.css')
CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config.json')
LAST_RESET_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.last_reset')

# ==========================================
# CONFIGURATION
# ==========================================
CONFIG = {
    # Editor command. 
    # For VS Code: ['code', TODO_FILE]
    # For LazyVim in Alacritty: ['alacritty', '-e', 'nvim', TODO_FILE]
    'EDITOR_CMD': ['code', TODO_FILE],

    # Default position (overridden by config.json if moved)
    'MARGIN_TOP': 60,
    'MARGIN_LEFT': 60,
    'MARGIN_BOTTOM': 60,

    # Widget Width (in pixels)
    'WIDTH': 380,
    'MAX_HEIGHT': 800, # Maximum height before scrolling
}
# ==========================================

def load_config():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, 'r') as f:
                return json.load(f)
        except:
            pass
    return {'MARGIN_TOP': CONFIG['MARGIN_TOP'], 'MARGIN_LEFT': CONFIG['MARGIN_LEFT'], 'MARGIN_BOTTOM': CONFIG['MARGIN_BOTTOM']}

def save_config(margin_top, margin_left, margin_bottom):
    with open(CONFIG_FILE, 'w') as f:
        json.dump({'MARGIN_TOP': margin_top, 'MARGIN_LEFT': margin_left, 'MARGIN_BOTTOM': margin_bottom}, f)


class TodoWidget(Gtk.Window):
    def __init__(self):
        super().__init__()
        
        # Setup Layer Shell for Wayland Desktop Widget
        GtkLayerShell.init_for_window(self)
        GtkLayerShell.set_layer(self, GtkLayerShell.Layer.BOTTOM) # Desktop wallpaper layer
        
        # Anchors: Top and Left only, to allow absolute positioning via margins
        GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.TOP, True)
        GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.BOTTOM, True)
        GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.LEFT, True)
        GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.RIGHT, False)
        
        saved_config = load_config()
        self.margin_top = saved_config.get('MARGIN_TOP', CONFIG['MARGIN_TOP'])
        self.margin_left = saved_config.get('MARGIN_LEFT', CONFIG['MARGIN_LEFT'])
        self.margin_bottom = saved_config.get('MARGIN_BOTTOM', CONFIG['MARGIN_BOTTOM'])
        
        # Margins
        GtkLayerShell.set_margin(self, GtkLayerShell.Edge.TOP, self.margin_top)
        GtkLayerShell.set_margin(self, GtkLayerShell.Edge.LEFT, self.margin_left)
        GtkLayerShell.set_margin(self, GtkLayerShell.Edge.BOTTOM, self.margin_bottom)
        
        self.set_size_request(CONFIG['WIDTH'], -1)
        
        # Main container
        self.main_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.add(self.main_box)
        
        # Header Box
        self.header_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        self.header_box.set_margin_bottom(8)
        self.main_box.pack_start(self.header_box, False, False, 0)
        
        # Header contents
        header = Gtk.Label(label="Tasks")
        header.set_name("header")
        header.set_halign(Gtk.Align.START)
        
        self.filter_switch = Gtk.Switch()
        self.filter_switch.set_valign(Gtk.Align.CENTER)
        self.filter_switch.get_style_context().add_class("filter-switch")
        self.filter_switch.connect("notify::active", lambda switch, gparam: self.set_filter("done" if switch.get_active() else "pending"))
        
        edit_btn = Gtk.Button()
        edit_btn.set_label("✎")
        edit_btn.set_name("edit-btn")
        edit_btn.set_valign(Gtk.Align.CENTER)
        edit_btn.connect("clicked", lambda w: subprocess.Popen(CONFIG['EDITOR_CMD']))
        
        spacer = Gtk.Box()
        self.header_box.pack_start(header, False, False, 0)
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
        
        self.last_reset_date = None
        if os.path.exists(LAST_RESET_FILE):
            try:
                with open(LAST_RESET_FILE, 'r') as f:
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
                with open(LAST_RESET_FILE, 'w') as f:
                    f.write(logical_date)
            except:
                pass

    def reset_daily_ritual(self):
        if not os.path.exists(TODO_FILE): return
        
        with open(TODO_FILE, 'r') as f:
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
            with open(TODO_FILE, 'w') as f:
                f.writelines(lines)
            self.last_mtime = os.path.getmtime(TODO_FILE)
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
        if new_config.get('MARGIN_TOP') != self.margin_top or new_config.get('MARGIN_LEFT') != self.margin_left or new_config.get('MARGIN_BOTTOM') != self.margin_bottom:
            self.margin_top = new_config.get('MARGIN_TOP', self.margin_top)
            self.margin_left = new_config.get('MARGIN_LEFT', self.margin_left)
            self.margin_bottom = new_config.get('MARGIN_BOTTOM', self.margin_bottom)
            GtkLayerShell.set_margin(self, GtkLayerShell.Edge.TOP, self.margin_top)
            GtkLayerShell.set_margin(self, GtkLayerShell.Edge.LEFT, self.margin_left)
            GtkLayerShell.set_margin(self, GtkLayerShell.Edge.BOTTOM, self.margin_bottom)

        # 2. Check for CSS changes
        if os.path.exists(CSS_FILE):
            current_css_mtime = os.path.getmtime(CSS_FILE)
            if current_css_mtime > getattr(self, 'last_css_mtime', 0):
                self.last_css_mtime = current_css_mtime
                self.apply_css()

        # 3. Check for Todo.md changes
        if not os.path.exists(TODO_FILE):
            return True
            
        current_mtime = os.path.getmtime(TODO_FILE)
        if current_mtime > self.last_mtime:
            self.last_mtime = current_mtime
            self.update_tasks()
        return True
        
    def write_task_toggle(self, line_idx, is_done):
        if not os.path.exists(TODO_FILE): return
        
        with open(TODO_FILE, 'r') as f:
            lines = f.readlines()
            
        if line_idx < len(lines):
            line = lines[line_idx]
            if is_done:
                lines[line_idx] = line.replace('[ ]', '[x]', 1)
            else:
                lines[line_idx] = line.replace('[x]', '[ ]', 1).replace('[X]', '[ ]', 1)
                
        with open(TODO_FILE, 'w') as f:
            f.writelines(lines)
            
        # Manually trigger update for instant feedback
        self.last_mtime = os.path.getmtime(TODO_FILE)
        self.update_tasks()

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
        
        if not os.path.exists(TODO_FILE):
            lbl = Gtk.Label(label="No todo.md found.")
            lbl.set_halign(Gtk.Align.START)
            self.tasks_box.pack_start(lbl, False, False, 0)
            self.show_all()
            return

        with open(TODO_FILE, 'r') as f:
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
                expander = Gtk.Expander(label=sec["name"])
                expander.get_style_context().add_class("section-expander")
                if sec["name"] in self.expanded_states:
                    expander.set_expanded(self.expanded_states[sec["name"]])
                else:
                    expander.set_expanded(True)
                expander.add(vbox)
                self.tasks_box.pack_start(expander, False, False, 0)
            else:
                self.tasks_box.pack_start(vbox, False, False, 0)
                
            for task in filtered_tasks:
                idx, text, is_done = task
                
                hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                hbox.get_style_context().add_class("task-box")
                if is_done:
                    hbox.get_style_context().add_class("task-box-done")
                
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
                vbox.pack_start(hbox, False, False, 0)

        self.show_all()

def main():
    app = TodoWidget()
    app.connect("destroy", Gtk.main_quit)
    Gtk.main()

if __name__ == '__main__':
    main()
