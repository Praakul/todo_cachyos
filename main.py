import os
import re
import subprocess
import sys
import json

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

    # Widget Width (in pixels)
    'WIDTH': 380,
}
# ==========================================

def load_config():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, 'r') as f:
                return json.load(f)
        except:
            pass
    return {'MARGIN_TOP': CONFIG['MARGIN_TOP'], 'MARGIN_LEFT': CONFIG['MARGIN_LEFT']}

def save_config(margin_top, margin_left):
    with open(CONFIG_FILE, 'w') as f:
        json.dump({'MARGIN_TOP': margin_top, 'MARGIN_LEFT': margin_left}, f)


class TodoWidget(Gtk.Window):
    def __init__(self):
        super().__init__()
        
        # Setup Layer Shell for Wayland Desktop Widget
        GtkLayerShell.init_for_window(self)
        GtkLayerShell.set_layer(self, GtkLayerShell.Layer.BOTTOM) # Desktop wallpaper layer
        
        # Anchors: Top and Left only, to allow absolute positioning via margins
        GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.TOP, True)
        GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.BOTTOM, False)
        GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.LEFT, True)
        GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.RIGHT, False)
        
        saved_config = load_config()
        self.margin_top = saved_config.get('MARGIN_TOP', CONFIG['MARGIN_TOP'])
        self.margin_left = saved_config.get('MARGIN_LEFT', CONFIG['MARGIN_LEFT'])
        
        # Margins
        GtkLayerShell.set_margin(self, GtkLayerShell.Edge.TOP, self.margin_top)
        GtkLayerShell.set_margin(self, GtkLayerShell.Edge.LEFT, self.margin_left)
        
        self.set_size_request(CONFIG['WIDTH'], -1)
        
        # Main container
        self.main_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.add(self.main_box)
        
        # Apply CSS
        self.apply_css()
        
        self.last_mtime = 0
        self.expanded_states = {} # Store which sections are expanded
        self.update_tasks()
        
        # Check for file changes every 1 second
        GLib.timeout_add_seconds(1, self.check_file)

    def check_file(self):
        new_config = load_config()
        if new_config.get('MARGIN_TOP') != self.margin_top or new_config.get('MARGIN_LEFT') != self.margin_left:
            self.margin_top = new_config.get('MARGIN_TOP', self.margin_top)
            self.margin_left = new_config.get('MARGIN_LEFT', self.margin_left)
            GtkLayerShell.set_margin(self, GtkLayerShell.Edge.TOP, self.margin_top)
            GtkLayerShell.set_margin(self, GtkLayerShell.Edge.LEFT, self.margin_left)

        if not os.path.exists(TODO_FILE):
            return True

    def apply_css(self):
        provider = Gtk.CssProvider()
        try:
            provider.load_from_path(CSS_FILE)
            Gtk.StyleContext.add_provider_for_screen(
                Gdk.Screen.get_default(),
                provider,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )
        except Exception as e:
            print(f"Failed to load CSS: {e}", file=sys.stderr)

    def check_file(self):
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

    def update_tasks(self):
        # Save expander states before clearing
        for child in self.main_box.get_children():
            if type(child) == Gtk.Expander:
                self.expanded_states[child.get_label()] = child.get_expanded()
            self.main_box.remove(child)
            
        # Header Box with Title and Edit Button
        header_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        header = Gtk.Label(label="Tasks")
        header.set_name("header")
        header.set_halign(Gtk.Align.START)
        
        edit_btn = Gtk.Button()
        edit_btn.set_label("✎")
        edit_btn.set_name("edit-btn")
        edit_btn.set_valign(Gtk.Align.CENTER)
        edit_btn.connect("clicked", lambda w: subprocess.Popen(CONFIG['EDITOR_CMD']))
        
        header_box.pack_start(header, False, False, 0)
        header_box.pack_start(edit_btn, False, False, 8)
        self.main_box.pack_start(header_box, False, False, 0)
        
        if not os.path.exists(TODO_FILE):
            lbl = Gtk.Label(label="No todo.md found.")
            lbl.set_halign(Gtk.Align.START)
            self.main_box.pack_start(lbl, False, False, 0)
            self.show_all()
            return

        with open(TODO_FILE, 'r') as f:
            lines = f.readlines()
            
        current_section_box = self.main_box # Default if no section
        
        for idx, line in enumerate(lines):
            line_str = line.strip()
            
            # Check for section heading
            sec_match = re.match(r'^#\s+(.*)', line_str)
            if sec_match:
                section_name = sec_match.group(1)
                expander = Gtk.Expander(label=section_name)
                expander.get_style_context().add_class("section-expander")
                
                # Restore state or default to True
                if section_name in self.expanded_states:
                    expander.set_expanded(self.expanded_states[section_name])
                else:
                    expander.set_expanded(True)
                    
                vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
                vbox.set_margin_start(8)
                vbox.set_margin_top(8)
                expander.add(vbox)
                
                self.main_box.pack_start(expander, False, False, 0)
                current_section_box = vbox
                continue
                
            # Check for tasks
            match = re.match(r'^- \[([ xX])\] (.*)', line_str)
            if match:
                is_done = match.group(1).lower() == 'x'
                text = match.group(2)
                
                hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                hbox.get_style_context().add_class("task-box")
                if is_done:
                    hbox.get_style_context().add_class("task-box-done")
                
                check = Gtk.CheckButton()
                check.set_active(is_done)
                check.connect("toggled", lambda btn, l_idx=idx: self.write_task_toggle(l_idx, btn.get_active()))
                
                task_lbl = Gtk.Label(label=text)
                task_lbl.set_halign(Gtk.Align.START)
                task_lbl.set_line_wrap(True)
                task_lbl.get_style_context().add_class("task-label")
                if is_done:
                    task_lbl.get_style_context().add_class("done")
                
                hbox.pack_start(check, False, False, 0)
                hbox.pack_start(task_lbl, False, False, 0)
                current_section_box.pack_start(hbox, False, False, 0)
                
        self.show_all()

def main():
    app = TodoWidget()
    app.connect("destroy", Gtk.main_quit)
    Gtk.main()

if __name__ == '__main__':
    main()
