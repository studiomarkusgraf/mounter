#!/usr/bin/env python3
"""
Samba Mount Manager - GUI tool for managing network folder and local partition automounts
Allows visual editing of /etc/fstab for CIFS/Samba mounts and local partitions
"""

import gi
gi.require_version('Gtk', '3.0')
from gi.repository import Gtk, GLib, Pango
import os
import sys
import subprocess
from pathlib import Path
import shutil
from datetime import datetime
import re
import threading
import shlex

class FstabEntry:
    """Represents a fstab mount entry"""
    def __init__(self, device="", mountpoint="", fstype="cifs", options="", dump="0", pass_num="0", comment=""):
        self.device = device
        self.mountpoint = mountpoint
        self.fstype = fstype
        self.options = options
        self.dump = dump
        self.pass_num = pass_num
        self.comment = comment
        self.is_comment = False
        
    def to_fstab_line(self):
        """Convert entry to fstab line format"""
        if self.is_comment:
            return self.comment
        return f"{self.device}\t{self.mountpoint}\t{self.fstype}\t{self.options}\t{self.dump}\t{self.pass_num}"
    
    @staticmethod
    def from_line(line):
        """Parse a fstab line into an entry"""
        entry = FstabEntry()
        line = line.rstrip('\n')
        
        if line.strip().startswith('#') or not line.strip():
            entry.is_comment = True
            entry.comment = line
            return entry
            
        parts = line.split()
        if len(parts) >= 6:
            entry.device = parts[0]
            entry.mountpoint = parts[1]
            entry.fstype = parts[2]
            entry.options = parts[3]
            entry.dump = parts[4]
            entry.pass_num = parts[5]
        elif len(parts) >= 4:
            entry.device = parts[0]
            entry.mountpoint = parts[1]
            entry.fstype = parts[2]
            entry.options = parts[3]
            
        return entry

class FstabManager:
    """Manages reading and writing fstab file"""
    
    FSTAB_PATH = "/etc/fstab"
    
    @staticmethod
    def read_fstab():
        """Read all entries from fstab"""
        entries = []
        try:
            with open(FstabManager.FSTAB_PATH, 'r') as f:
                for line in f:
                    entries.append(FstabEntry.from_line(line))
        except PermissionError:
            raise Exception("Permission denied reading /etc/fstab. Run with sudo.")
        except FileNotFoundError:
            raise Exception("/etc/fstab not found")
        return entries
    
    @staticmethod
    def get_cifs_entries():
        """Get only CIFS/Samba entries from fstab"""
        all_entries = FstabManager.read_fstab()
        return [e for e in all_entries if not e.is_comment and e.fstype == "cifs"]
    
    @staticmethod
    def get_local_entries():
        """Get local filesystem entries from fstab (ext4, ntfs, vfat, exfat, etc.)"""
        all_entries = FstabManager.read_fstab()
        local_fstypes = ['ext4', 'ext3', 'ext2', 'ntfs', 'vfat', 'exfat', 'xfs', 'btrfs', 'f2fs']
        return [e for e in all_entries if not e.is_comment and e.fstype in local_fstypes]
    
    @staticmethod
    def get_available_partitions():
        """Get list of available block devices that could be mounted"""
        partitions = []
        try:
            # Use lsblk to get partition information
            result = subprocess.run(
                ['lsblk', '-nlo', 'NAME,SIZE,FSTYPE,LABEL,UUID,MOUNTPOINT'],
                capture_output=True,
                text=True,
                timeout=5
            )
            
            if result.returncode == 0:
                for line in result.stdout.strip().split('\n'):
                    parts = line.split()
                    if len(parts) >= 3:
                        name = parts[0]
                        size = parts[1]
                        fstype = parts[2] if len(parts) > 2 else ''
                        label = parts[3] if len(parts) > 3 else ''
                        uuid = parts[4] if len(parts) > 4 else ''
                        mountpoint = parts[5] if len(parts) > 5 else ''
                        
                        # Skip loop devices, system partitions, and already mounted ones in standard locations
                        if (fstype and not name.startswith('loop') and 
                            fstype not in ['swap', 'LVM2_member', 'linux_raid_member']):
                            partitions.append({
                                'device': f"/dev/{name}",
                                'size': size,
                                'fstype': fstype,
                                'label': label,
                                'uuid': uuid,
                                'mountpoint': mountpoint
                            })
        except Exception as e:
            print(f"Error getting partitions: {e}")
        
        return partitions
    
    @staticmethod
    def backup_fstab():
        """Create a backup of fstab"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = f"/etc/fstab.backup.{timestamp}"
        try:
            shutil.copy2(FstabManager.FSTAB_PATH, backup_path)
            return backup_path
        except PermissionError:
            raise Exception("Permission denied. Run with sudo.")
    
    @staticmethod
    def write_fstab(entries):
        """Write entries back to fstab"""
        # Backup first
        backup_path = FstabManager.backup_fstab()
        
        try:
            with open(FstabManager.FSTAB_PATH, 'w') as f:
                for entry in entries:
                    f.write(entry.to_fstab_line() + '\n')
            return True, backup_path
        except PermissionError:
            raise Exception("Permission denied writing /etc/fstab. Run with sudo.")
    
    @staticmethod
    def test_mount(entry):
        """Test if a mount works"""
        try:
            result = subprocess.run(['mount', entry.mountpoint], 
                                  capture_output=True, text=True, timeout=10)
            return result.returncode == 0, result.stderr
        except subprocess.TimeoutExpired:
            return False, "Mount operation timed out"
        except Exception as e:
            return False, str(e)

class NetworkBrowserDialog(Gtk.Dialog):
class MountDialog(Gtk.Dialog):
    """Dialog for adding/editing mount entries"""
    
    def __init__(self, parent, entry=None):
        title = "Edit Mount" if entry else "Add New Mount"
        super().__init__(title=title, parent=parent, flags=0)
        self.add_buttons(
            Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL,
            Gtk.STOCK_OK, Gtk.ResponseType.OK
        )
        
        self.set_default_size(600, 400)
        self.entry = entry if entry else FstabEntry()
        
        box = self.get_content_area()
        box.set_spacing(6)
        box.set_margin_start(10)
        box.set_margin_end(10)
        box.set_margin_top(10)
        box.set_margin_bottom(10)
        
        # Create form grid
        grid = Gtk.Grid()
        grid.set_column_spacing(10)
        grid.set_row_spacing(10)
        
        # Server/Share field
        label = Gtk.Label(label="Server/Share:", xalign=0)
        hbox_server = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.device_entry = Gtk.Entry()
        self.device_entry.set_text(self.entry.device)
        self.device_entry.set_placeholder_text("//server/share")
        hbox_server.pack_start(self.device_entry, True, True, 0)
        browse_server_btn = Gtk.Button(label="Browse...")
        browse_server_btn.connect("clicked", self.on_browse_server)
        hbox_server.pack_start(browse_server_btn, False, False, 0)
        grid.attach(label, 0, 0, 1, 1)
        grid.attach(hbox_server, 1, 0, 1, 1)
        
        # Mount Point field
        label = Gtk.Label(label="Mount Point:", xalign=0)
        hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.mountpoint_entry = Gtk.Entry()
        self.mountpoint_entry.set_text(self.entry.mountpoint)
        self.mountpoint_entry.set_placeholder_text("/mnt/network_folder")
        hbox.pack_start(self.mountpoint_entry, True, True, 0)
        browse_btn = Gtk.Button(label="Browse...")
        browse_btn.connect("clicked", self.on_browse_mountpoint)
        hbox.pack_start(browse_btn, False, False, 0)
        grid.attach(label, 0, 1, 1, 1)
        grid.attach(hbox, 1, 1, 1, 1)
        
        # Username field
        label = Gtk.Label(label="Username:", xalign=0)
        self.username_entry = Gtk.Entry()
        self.username_entry.set_placeholder_text("domain\\username or username")
        grid.attach(label, 0, 2, 1, 1)
        grid.attach(self.username_entry, 1, 2, 1, 1)
        
        # Password field
        label = Gtk.Label(label="Password:", xalign=0)
        self.password_entry = Gtk.Entry()
        self.password_entry.set_visibility(False)
        self.password_entry.set_placeholder_text("password (optional, use credentials file)")
        grid.attach(label, 0, 3, 1, 1)
        grid.attach(self.password_entry, 1, 3, 1, 1)
        
        # Domain field
        label = Gtk.Label(label="Domain:", xalign=0)
        self.domain_entry = Gtk.Entry()
        self.domain_entry.set_placeholder_text("WORKGROUP or domain (optional)")
        grid.attach(label, 0, 4, 1, 1)
        grid.attach(self.domain_entry, 1, 4, 1, 1)
        
        # Options field (advanced)
        expander = Gtk.Expander(label="Advanced Options")
        advanced_grid = Gtk.Grid()
        advanced_grid.set_column_spacing(10)
        advanced_grid.set_row_spacing(10)
        advanced_grid.set_margin_start(10)
        advanced_grid.set_margin_top(10)
        
        label = Gtk.Label(label="Additional Options:", xalign=0)
        self.options_entry = Gtk.Entry()
        self.options_entry.set_placeholder_text("uid=1000,gid=1000,file_mode=0755")
        advanced_grid.attach(label, 0, 0, 1, 1)
        advanced_grid.attach(self.options_entry, 1, 0, 1, 1)
        
        # Mount at boot checkbox
        self.noauto_check = Gtk.CheckButton(label="Mount automatically at boot")
        self.noauto_check.set_active(True)
        advanced_grid.attach(self.noauto_check, 0, 1, 2, 1)
        
        # User mountable checkbox
        self.user_check = Gtk.CheckButton(label="Allow regular users to mount")
        advanced_grid.attach(self.user_check, 0, 2, 2, 1)
        
        expander.add(advanced_grid)
        grid.attach(expander, 0, 5, 2, 1)
        
        # Parse existing options if editing
        if entry and entry.options:
            self._parse_options(entry.options)
        
        box.pack_start(grid, True, True, 0)
        
        # Info label
        info_label = Gtk.Label()
        info_label.set_markup("<small><i>Note: Mount point directory will be created if it doesn't exist.</i></small>")
        info_label.set_xalign(0)
        box.pack_start(info_label, False, False, 0)
        
        self.show_all()
    
    def _parse_options(self, options_str):
        """Parse existing options string"""
        options = options_str.split(',')
        other_options = []
        
        for opt in options:
            if '=' in opt:
                key, value = opt.split('=', 1)
                if key == 'username':
                    self.username_entry.set_text(value)
                elif key == 'password':
                    self.password_entry.set_text(value)
                elif key == 'domain':
                    self.domain_entry.set_text(value)
                else:
                    other_options.append(opt)
            else:
                if opt == 'noauto':
                    self.noauto_check.set_active(False)
                elif opt == 'user':
                    self.user_check.set_active(True)
                else:
                    other_options.append(opt)
        
        if other_options:
            self.options_entry.set_text(','.join(other_options))
    
    def on_browse_mountpoint(self, button):
        """Open folder chooser for mount point"""
        dialog = Gtk.FileChooserDialog(
            title="Choose Mount Point",
            parent=self,
            action=Gtk.FileChooserAction.SELECT_FOLDER
        )
        dialog.add_buttons(
            Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL,
            Gtk.STOCK_OPEN, Gtk.ResponseType.OK
        )
        
        # Add root and home directories to sidebar
        try:
            dialog.add_shortcut_folder('/')
        except:
            pass
        
        try:
            home_dir = os.path.expanduser('~')
            dialog.add_shortcut_folder(home_dir)
        except:
            pass
        
        try:
            if os.path.exists('/mnt'):
                dialog.add_shortcut_folder('/mnt')
        except:
            pass
        
        try:
            if os.path.exists('/media'):
                dialog.add_shortcut_folder('/media')
        except:
            pass
        
        # Start in /mnt or /media by default
        if os.path.exists('/mnt'):
            dialog.set_current_folder('/mnt')
        elif os.path.exists('/media'):
            dialog.set_current_folder('/media')
        
        # Enable creating new folders
        dialog.set_create_folders(True)
        
        response = dialog.run()
        if response == Gtk.ResponseType.OK:
            self.mountpoint_entry.set_text(dialog.get_filename())
        dialog.destroy()
    
    def on_browse_server(self, button):
        """Open network browser for SMB shares"""
        dialog = NetworkBrowserDialog(self)
        response = dialog.run()
        if response == Gtk.ResponseType.OK:
            path = dialog.get_selected_path()
            if path:
                self.device_entry.set_text(path)
        dialog.destroy()
    
    def get_entry(self):
        """Build FstabEntry from form data"""
        entry = FstabEntry()
        entry.device = self.device_entry.get_text().strip()
        entry.mountpoint = self.mountpoint_entry.get_text().strip()
        entry.fstype = "cifs"
        
        # Build options string
        options = []
        
        username = self.username_entry.get_text().strip()
        if username:
            options.append(f"username={username}")
        
        password = self.password_entry.get_text().strip()
        if password:
            options.append(f"password={password}")
        
        domain = self.domain_entry.get_text().strip()
        if domain:
            options.append(f"domain={domain}")
        
        # Add mount behavior options
        if not self.noauto_check.get_active():
            options.append("noauto")
        
        if self.user_check.get_active():
            options.append("user")
        
        # Get current user's uid/gid as defaults
        uid = os.getuid()
        gid = os.getgid()
        options.append(f"uid={uid}")
        options.append(f"gid={gid}")
        
        # Add any additional options
        additional = self.options_entry.get_text().strip()
        if additional:
            options.append(additional)
        
        entry.options = ','.join(options)
        entry.dump = "0"
        entry.pass_num = "0"
        
        return entry
    
    def validate(self):
        """Validate form data"""
        device = self.device_entry.get_text().strip()
        mountpoint = self.mountpoint_entry.get_text().strip()
        
        if not device:
            return False, "Server/Share is required"
        
        if not device.startswith('//'):
            return False, "Server/Share must start with '//' (e.g., //server/share)"
        
        if not mountpoint:
            return False, "Mount Point is required"
        
        if not mountpoint.startswith('/'):
            return False, "Mount Point must be an absolute path starting with '/'"
        
        return True, ""

class LocalPartitionDialog(Gtk.Dialog):
    """Dialog for adding/editing local partition entries"""
    
    def __init__(self, parent, entry=None):
        title = "Edit Local Partition Mount" if entry else "Add Local Partition Mount"
        super().__init__(title=title, parent=parent, flags=0)
        self.add_buttons(
            Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL,
            Gtk.STOCK_OK, Gtk.ResponseType.OK
        )
        
        self.set_default_size(600, 450)
        self.entry = entry if entry else FstabEntry()
        self.available_partitions = FstabManager.get_available_partitions()
        
        box = self.get_content_area()
        box.set_spacing(6)
        box.set_margin_start(10)
        box.set_margin_end(10)
        box.set_margin_top(10)
        box.set_margin_bottom(10)
        
        # Create form grid
        grid = Gtk.Grid()
        grid.set_column_spacing(10)
        grid.set_row_spacing(10)
        
        # Device selection
        label = Gtk.Label(label="Device:", xalign=0)
        device_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        
        # Device dropdown
        self.device_store = Gtk.ListStore(str, str)  # display, device path
        for part in self.available_partitions:
            display = f"{part['device']} - {part['size']} {part['fstype']}"
            if part['label']:
                display += f" ({part['label']})"
            self.device_store.append([display, part['device']])
        
        self.device_combo = Gtk.ComboBox.new_with_model(self.device_store)
        renderer_text = Gtk.CellRendererText()
        self.device_combo.pack_start(renderer_text, True)
        self.device_combo.add_attribute(renderer_text, "text", 0)
        self.device_combo.set_entry_text_column(0)
        
        # If editing, try to select the current device
        if self.entry.device:
            for i, row in enumerate(self.device_store):
                if row[1] == self.entry.device or row[1].startswith(f"UUID={self.entry.device}"):
                    self.device_combo.set_active(i)
                    break
        
        device_box.pack_start(self.device_combo, True, True, 0)
        
        # Manual entry option
        self.device_entry = Gtk.Entry()
        self.device_entry.set_placeholder_text("or enter device/UUID manually")
        if self.entry.device and self.device_combo.get_active() < 0:
            self.device_entry.set_text(self.entry.device)
        device_box.pack_start(self.device_entry, True, True, 0)
        
        grid.attach(label, 0, 0, 1, 1)
        grid.attach(device_box, 1, 0, 1, 1)
        
        # Use UUID checkbox
        self.use_uuid_check = Gtk.CheckButton(label="Use UUID instead of device path (recommended)")
        self.use_uuid_check.set_active(True)
        if self.entry.device and self.entry.device.startswith("UUID="):
            self.use_uuid_check.set_active(True)
        grid.attach(self.use_uuid_check, 1, 1, 1, 1)
        
        # Filesystem type
        label = Gtk.Label(label="Filesystem Type:", xalign=0)
        self.fstype_store = Gtk.ListStore(str)
        for fs in ['ext4', 'ext3', 'ext2', 'ntfs', 'vfat', 'exfat', 'xfs', 'btrfs']:
            self.fstype_store.append([fs])
        
        self.fstype_combo = Gtk.ComboBox.new_with_model(self.fstype_store)
        renderer_text = Gtk.CellRendererText()
        self.fstype_combo.pack_start(renderer_text, True)
        self.fstype_combo.add_attribute(renderer_text, "text", 0)
        
        # Set default or current fstype
        fstype = self.entry.fstype if self.entry.fstype and self.entry.fstype != "cifs" else "ext4"
        for i, row in enumerate(self.fstype_store):
            if row[0] == fstype:
                self.fstype_combo.set_active(i)
                break
        
        grid.attach(label, 0, 2, 1, 1)
        grid.attach(self.fstype_combo, 1, 2, 1, 1)
        
        # Mount Point field
        label = Gtk.Label(label="Mount Point:", xalign=0)
        hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.mountpoint_entry = Gtk.Entry()
        self.mountpoint_entry.set_text(self.entry.mountpoint)
        self.mountpoint_entry.set_placeholder_text("/mnt/my_partition")
        hbox.pack_start(self.mountpoint_entry, True, True, 0)
        browse_btn = Gtk.Button(label="Browse...")
        browse_btn.connect("clicked", self.on_browse_mountpoint)
        hbox.pack_start(browse_btn, False, False, 0)
        grid.attach(label, 0, 3, 1, 1)
        grid.attach(hbox, 1, 3, 1, 1)
        
        # Mount options
        options_frame = Gtk.Frame(label="Mount Options")
        options_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        options_box.set_margin_start(10)
        options_box.set_margin_end(10)
        options_box.set_margin_top(10)
        options_box.set_margin_bottom(10)
        
        # User option
        self.user_check = Gtk.CheckButton(label="user")
        self.user_check.set_active(True)
        self.user_check.set_tooltip_text("Allow regular users to mount/unmount this filesystem without sudo. Essential for password-less access.")
        options_box.pack_start(self.user_check, False, False, 0)
        
        # Noauto option
        self.noauto_check = Gtk.CheckButton(label="noauto")
        self.noauto_check.set_active(True)
        self.noauto_check.set_tooltip_text("Do not automatically mount at boot. Prevents password prompts during startup and allows manual mounting only.")
        options_box.pack_start(self.noauto_check, False, False, 0)
        
        # Defaults option
        self.defaults_check = Gtk.CheckButton(label="defaults")
        self.defaults_check.set_active(False)
        self.defaults_check.set_tooltip_text("Use default mount options: rw, suid, dev, exec, auto, nouser, async. Disabling allows custom options.")
        options_box.pack_start(self.defaults_check, False, False, 0)
        
        # Read-write option
        self.rw_check = Gtk.CheckButton(label="rw")
        self.rw_check.set_active(True)
        self.rw_check.set_tooltip_text("Mount the filesystem read-write. Allows both reading and writing files.")
        self.rw_check.connect("toggled", self._on_rw_toggled)
        options_box.pack_start(self.rw_check, False, False, 0)
        
        # Read-only option
        self.ro_check = Gtk.CheckButton(label="ro")
        self.ro_check.set_active(False)
        self.ro_check.set_tooltip_text("Mount the filesystem read-only. No modifications can be made.")
        self.ro_check.connect("toggled", self._on_ro_toggled)
        options_box.pack_start(self.ro_check, False, False, 0)
        
        # Exec option
        self.exec_check = Gtk.CheckButton(label="exec")
        self.exec_check.set_active(True)
        self.exec_check.set_tooltip_text("Permit execution of binaries on this filesystem.")
        self.exec_check.connect("toggled", self._on_exec_toggled)
        options_box.pack_start(self.exec_check, False, False, 0)
        
        # Noexec option
        self.noexec_check = Gtk.CheckButton(label="noexec")
        self.noexec_check.set_active(False)
        self.noexec_check.set_tooltip_text("Do not allow execution of binaries. Good for security on data partitions.")
        self.noexec_check.connect("toggled", self._on_noexec_toggled)
        options_box.pack_start(self.noexec_check, False, False, 0)
        
        # Suid option
        self.suid_check = Gtk.CheckButton(label="suid")
        self.suid_check.set_active(False)
        self.suid_check.set_tooltip_text("Allow set-user-identifier and set-group-identifier bits to take effect.")
        self.suid_check.connect("toggled", self._on_suid_toggled)
        options_box.pack_start(self.suid_check, False, False, 0)
        
        # Nosuid option
        self.nosuid_check = Gtk.CheckButton(label="nosuid")
        self.nosuid_check.set_active(True)
        self.nosuid_check.set_tooltip_text("Block set-user-identifier and set-group-identifier bits. Recommended for security.")
        self.nosuid_check.connect("toggled", self._on_nosuid_toggled)
        options_box.pack_start(self.nosuid_check, False, False, 0)
        
        # Dev option
        self.dev_check = Gtk.CheckButton(label="dev")
        self.dev_check.set_active(False)
        self.dev_check.set_tooltip_text("Interpret character or block special devices on the filesystem.")
        self.dev_check.connect("toggled", self._on_dev_toggled)
        options_box.pack_start(self.dev_check, False, False, 0)
        
        # Nodev option
        self.nodev_check = Gtk.CheckButton(label="nodev")
        self.nodev_check.set_active(True)
        self.nodev_check.set_tooltip_text("Do not interpret character or block special devices. Recommended for security.")
        self.nodev_check.connect("toggled", self._on_nodev_toggled)
        options_box.pack_start(self.nodev_check, False, False, 0)
        
        # Nofail option
        self.nofail_check = Gtk.CheckButton(label="nofail")
        self.nofail_check.set_active(True)
        self.nofail_check.set_tooltip_text("Do not report errors if the device does not exist. System will boot even if mount fails.")
        options_box.pack_start(self.nofail_check, False, False, 0)
        
        # x-gvfs-show option
        self.xgvfsshow_check = Gtk.CheckButton(label="x-gvfs-show")
        self.xgvfsshow_check.set_active(True)
        self.xgvfsshow_check.set_tooltip_text("Show this mount in file managers (Nautilus, Thunar, etc.).")
        options_box.pack_start(self.xgvfsshow_check, False, False, 0)
        
        # Async option
        self.async_check = Gtk.CheckButton(label="async")
        self.async_check.set_active(True)
        self.async_check.set_tooltip_text("Perform I/O asynchronously for better performance. Data is cached before writing to disk.")
        self.async_check.connect("toggled", self._on_async_toggled)
        options_box.pack_start(self.async_check, False, False, 0)
        
        # Sync option
        self.sync_check = Gtk.CheckButton(label="sync")
        self.sync_check.set_active(False)
        self.sync_check.set_tooltip_text("Perform I/O synchronously. All writes are immediate but slower. Useful for USB drives.")
        self.sync_check.connect("toggled", self._on_sync_toggled)
        options_box.pack_start(self.sync_check, False, False, 0)
        
        info_label = Gtk.Label(label="<i>For password-less access:\n• Enable 'user' to allow mounting without sudo\n• Enable 'noauto' to prevent boot-time mount attempts\n• Common safe combination: user,noauto,rw,nosuid,nodev,nofail</i>", xalign=0)
        info_label.set_use_markup(True)
        info_label.set_line_wrap(True)
        options_box.pack_start(info_label, False, False, 0)
        
        # Additional options
        label = Gtk.Label(label="Additional Options:", xalign=0)
        options_box.pack_start(label, False, False, 0)
        
        self.options_entry = Gtk.Entry()
        self.options_entry.set_placeholder_text("e.g., uid=1000,gid=1000,umask=022")
        if self.entry.options:
            # Parse existing options
            self._parse_mount_options(self.entry.options)
        
        options_box.pack_start(self.options_entry, False, False, 0)
        
        options_frame.add(options_box)
        grid.attach(options_frame, 0, 4, 2, 1)
        
        box.pack_start(grid, True, True, 0)
        self.show_all()
    
    def _on_rw_toggled(self, button):
        """Handle rw/ro mutual exclusion"""
        if button.get_active():
            self.ro_check.set_active(False)
    
    def _on_ro_toggled(self, button):
        """Handle ro/rw mutual exclusion"""
        if button.get_active():
            self.rw_check.set_active(False)
    
    def _on_exec_toggled(self, button):
        """Handle exec/noexec mutual exclusion"""
        if button.get_active():
            self.noexec_check.set_active(False)
    
    def _on_noexec_toggled(self, button):
        """Handle noexec/exec mutual exclusion"""
        if button.get_active():
            self.exec_check.set_active(False)
    
    def _on_suid_toggled(self, button):
        """Handle suid/nosuid mutual exclusion"""
        if button.get_active():
            self.nosuid_check.set_active(False)
    
    def _on_nosuid_toggled(self, button):
        """Handle nosuid/suid mutual exclusion"""
        if button.get_active():
            self.suid_check.set_active(False)
    
    def _on_dev_toggled(self, button):
        """Handle dev/nodev mutual exclusion"""
        if button.get_active():
            self.nodev_check.set_active(False)
    
    def _on_nodev_toggled(self, button):
        """Handle nodev/dev mutual exclusion"""
        if button.get_active():
            self.dev_check.set_active(False)
    
    def _on_async_toggled(self, button):
        """Handle async/sync mutual exclusion"""
        if button.get_active():
            self.sync_check.set_active(False)
    
    def _on_sync_toggled(self, button):
        """Handle sync/async mutual exclusion"""
        if button.get_active():
            self.async_check.set_active(False)
    
    def _parse_mount_options(self, options_str):
        """Parse existing options string and set checkboxes"""
        opts = options_str.split(',')
        custom_opts = []
        
        for opt in opts:
            if opt == 'user':
                self.user_check.set_active(True)
            elif opt == 'noauto':
                self.noauto_check.set_active(True)
            elif opt == 'defaults':
                self.defaults_check.set_active(True)
            elif opt == 'rw':
                self.rw_check.set_active(True)
                self.ro_check.set_active(False)
            elif opt == 'ro':
                self.ro_check.set_active(True)
                self.rw_check.set_active(False)
            elif opt == 'exec':
                self.exec_check.set_active(True)
                self.noexec_check.set_active(False)
            elif opt == 'noexec':
                self.noexec_check.set_active(True)
                self.exec_check.set_active(False)
            elif opt == 'suid':
                self.suid_check.set_active(True)
                self.nosuid_check.set_active(False)
            elif opt == 'nosuid':
                self.nosuid_check.set_active(True)
                self.suid_check.set_active(False)
            elif opt == 'dev':
                self.dev_check.set_active(True)
                self.nodev_check.set_active(False)
            elif opt == 'nodev':
                self.nodev_check.set_active(True)
                self.dev_check.set_active(False)
            elif opt == 'nofail':
                self.nofail_check.set_active(True)
            elif opt == 'x-gvfs-show':
                self.xgvfsshow_check.set_active(True)
            elif opt == 'async':
                self.async_check.set_active(True)
                self.sync_check.set_active(False)
            elif opt == 'sync':
                self.sync_check.set_active(True)
                self.async_check.set_active(False)
            else:
                custom_opts.append(opt)
        
        if custom_opts:
            self.options_entry.set_text(','.join(custom_opts))
    
    def on_browse_mountpoint(self, button):
        """Browse for mount point directory"""
        dialog = Gtk.FileChooserDialog(
            title="Choose Mount Point",
            parent=self,
            action=Gtk.FileChooserAction.SELECT_FOLDER
        )
        dialog.add_buttons(
            Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL,
            Gtk.STOCK_OPEN, Gtk.ResponseType.OK
        )
        
        response = dialog.run()
        if response == Gtk.ResponseType.OK:
            self.mountpoint_entry.set_text(dialog.get_filename())
        dialog.destroy()
    
    def get_entry(self):
        """Build FstabEntry from form data"""
        entry = FstabEntry()
        
        # Get device
        device = self.device_entry.get_text().strip()
        if not device:
            # Get from combo box
            tree_iter = self.device_combo.get_active_iter()
            if tree_iter is not None:
                model = self.device_combo.get_model()
                device = model[tree_iter][1]
        
        # Convert to UUID if requested
        if device and self.use_uuid_check.get_active() and not device.startswith("UUID="):
            # Try to get UUID for this device
            try:
                result = subprocess.run(
                    ['blkid', '-s', 'UUID', '-o', 'value', device],
                    capture_output=True,
                    text=True,
                    timeout=5
                )
                if result.returncode == 0 and result.stdout.strip():
                    device = f"UUID={result.stdout.strip()}"
            except Exception:
                pass  # Keep device path if UUID lookup fails
        
        entry.device = device
        entry.mountpoint = self.mountpoint_entry.get_text().strip()
        
        # Get filesystem type
        tree_iter = self.fstype_combo.get_active_iter()
        if tree_iter is not None:
            model = self.fstype_combo.get_model()
            entry.fstype = model[tree_iter][0]
        else:
            entry.fstype = "ext4"
        
        # Build options string from checkboxes
        options = []
        
        if self.defaults_check.get_active():
            options.append("defaults")
        
        if self.user_check.get_active():
            options.append("user")
        
        if self.noauto_check.get_active():
            options.append("noauto")
        
        # Read/Write options (mutually exclusive)
        if self.rw_check.get_active() and not self.ro_check.get_active():
            options.append("rw")
        elif self.ro_check.get_active():
            options.append("ro")
        
        # Execute options (mutually exclusive)
        if self.exec_check.get_active() and not self.noexec_check.get_active():
            options.append("exec")
        elif self.noexec_check.get_active():
            options.append("noexec")
        
        # Suid options (mutually exclusive)
        if self.suid_check.get_active() and not self.nosuid_check.get_active():
            options.append("suid")
        elif self.nosuid_check.get_active():
            options.append("nosuid")
        
        # Dev options (mutually exclusive)
        if self.dev_check.get_active() and not self.nodev_check.get_active():
            options.append("dev")
        elif self.nodev_check.get_active():
            options.append("nodev")
        
        if self.nofail_check.get_active():
            options.append("nofail")
        
        if self.xgvfsshow_check.get_active():
            options.append("x-gvfs-show")
        
        # Sync/Async options (mutually exclusive)
        if self.sync_check.get_active() and not self.async_check.get_active():
            options.append("sync")
        elif self.async_check.get_active():
            options.append("async")
        
        # Add any additional options from text entry
        additional = self.options_entry.get_text().strip()
        if additional:
            for opt in additional.split(','):
                opt = opt.strip()
                if opt:
                    options.append(opt)
        
        # Default options if none specified
        if not options:
            options = ["defaults"]
        
        entry.options = ','.join(options)
        entry.dump = "0"
        entry.pass_num = "0"
        
        return entry
    
    def validate(self):
        """Validate form data"""
        device = self.device_entry.get_text().strip()
        if not device:
            tree_iter = self.device_combo.get_active_iter()
            if tree_iter is None:
                return False, "Device is required"
        
        mountpoint = self.mountpoint_entry.get_text().strip()
        if not mountpoint:
            return False, "Mount Point is required"
        
        if not mountpoint.startswith('/'):
            return False, "Mount Point must be an absolute path starting with '/'"
        
        tree_iter = self.fstype_combo.get_active_iter()
        if tree_iter is None:
            return False, "Filesystem type is required"
        
        return True, ""

class SambaMountManager(Gtk.Window):
    """Main application window"""
    
    def __init__(self):
        super().__init__(title="Mount Manager - Network & Local Partitions")
        self.set_default_size(900, 600)
        self.set_border_width(10)
        
        # Check for root privileges
        if os.geteuid() != 0:
            self.show_warning_not_root()
        
        # Main container
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.add(vbox)
        
        # Create notebook for tabs
        self.notebook = Gtk.Notebook()
        vbox.pack_start(self.notebook, True, True, 0)
        
        # Samba mounts tab
        samba_page = self.create_samba_page()
        self.notebook.append_page(samba_page, Gtk.Label(label="Network Shares (Samba/CIFS)"))
        
        # Local partitions tab
        local_page = self.create_local_page()
        self.notebook.append_page(local_page, Gtk.Label(label="Local Partitions"))
        
        # Status bar
        self.statusbar = Gtk.Statusbar()
        vbox.pack_start(self.statusbar, False, False, 0)
        
        # Load initial data
        self.load_samba_mounts()
        self.load_local_mounts()
        
        self.show_all()
    
    def create_samba_page(self):
        """Create the Samba mounts management page"""
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        
        # Toolbar
        toolbar = Gtk.Toolbar()
        vbox.pack_start(toolbar, False, False, 0)
        
        # Add button
        add_button = Gtk.ToolButton(stock_id=Gtk.STOCK_ADD)
        add_button.set_tooltip_text("Add new Samba mount")
        add_button.connect("clicked", self.on_samba_add_clicked)
        toolbar.insert(add_button, 0)
        
        # Edit button
        self.samba_edit_button = Gtk.ToolButton(stock_id=Gtk.STOCK_EDIT)
        self.samba_edit_button.set_tooltip_text("Edit selected mount")
        self.samba_edit_button.set_sensitive(False)
        self.samba_edit_button.connect("clicked", self.on_samba_edit_clicked)
        toolbar.insert(self.samba_edit_button, 1)
        
        # Delete button
        self.samba_delete_button = Gtk.ToolButton(stock_id=Gtk.STOCK_DELETE)
        self.samba_delete_button.set_tooltip_text("Delete selected mount")
        self.samba_delete_button.set_sensitive(False)
        self.samba_delete_button.connect("clicked", self.on_samba_delete_clicked)
        toolbar.insert(self.samba_delete_button, 2)
        
        toolbar.insert(Gtk.SeparatorToolItem(), 3)
        
        # Refresh button
        refresh_button = Gtk.ToolButton(stock_id=Gtk.STOCK_REFRESH)
        refresh_button.set_tooltip_text("Reload from fstab")
        refresh_button.connect("clicked", self.on_samba_refresh_clicked)
        toolbar.insert(refresh_button, 4)
        
        # Test mount button
        self.samba_test_button = Gtk.ToolButton(stock_id=Gtk.STOCK_EXECUTE)
        self.samba_test_button.set_tooltip_text("Test mount selected entry")
        self.samba_test_button.set_sensitive(False)
        self.samba_test_button.connect("clicked", self.on_samba_test_clicked)
        toolbar.insert(self.samba_test_button, 5)
        
        toolbar.insert(Gtk.SeparatorToolItem(), 6)
        
        # Reload/Apply mounts button
        reload_button = Gtk.ToolButton(stock_id=Gtk.STOCK_APPLY)
        reload_button.set_tooltip_text("Apply changes - reload all mounts from fstab")
        reload_button.connect("clicked", self.on_reload_mounts_clicked)
        toolbar.insert(reload_button, 7)
        
        # List view with scrolling
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_vexpand(True)
        vbox.pack_start(scrolled, True, True, 0)
        
        # Create list store: server, mountpoint, options, entry_object
        self.samba_liststore = Gtk.ListStore(str, str, str, object)
        
        self.samba_treeview = Gtk.TreeView(model=self.samba_liststore)
        
        # Server column
        renderer = Gtk.CellRendererText()
        column = Gtk.TreeViewColumn("Server/Share", renderer, text=0)
        column.set_resizable(True)
        column.set_min_width(200)
        self.samba_treeview.append_column(column)
        
        # Mount point column
        renderer = Gtk.CellRendererText()
        column = Gtk.TreeViewColumn("Mount Point", renderer, text=1)
        column.set_resizable(True)
        column.set_min_width(200)
        self.samba_treeview.append_column(column)
        
        # Options column
        renderer = Gtk.CellRendererText()
        renderer.set_property("ellipsize", Pango.EllipsizeMode.END)
        column = Gtk.TreeViewColumn("Options", renderer, text=2)
        column.set_resizable(True)
        column.set_expand(True)
        self.samba_treeview.append_column(column)
        
        # Selection handling
        self.samba_selection = self.samba_treeview.get_selection()
        self.samba_selection.connect("changed", self.on_samba_selection_changed)
        
        scrolled.add(self.samba_treeview)
        
        return vbox
    
    def create_local_page(self):
        """Create the local partitions management page"""
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        
        # Toolbar
        toolbar = Gtk.Toolbar()
        vbox.pack_start(toolbar, False, False, 0)
        
        # Add button
        add_button = Gtk.ToolButton(stock_id=Gtk.STOCK_ADD)
        add_button.set_tooltip_text("Add new local partition mount")
        add_button.connect("clicked", self.on_local_add_clicked)
        toolbar.insert(add_button, 0)
        
        # Edit button
        self.local_edit_button = Gtk.ToolButton(stock_id=Gtk.STOCK_EDIT)
        self.local_edit_button.set_tooltip_text("Edit selected mount")
        self.local_edit_button.set_sensitive(False)
        self.local_edit_button.connect("clicked", self.on_local_edit_clicked)
        toolbar.insert(self.local_edit_button, 1)
        
        # Delete button
        self.local_delete_button = Gtk.ToolButton(stock_id=Gtk.STOCK_DELETE)
        self.local_delete_button.set_tooltip_text("Delete selected mount")
        self.local_delete_button.set_sensitive(False)
        self.local_delete_button.connect("clicked", self.on_local_delete_clicked)
        toolbar.insert(self.local_delete_button, 2)
        
        toolbar.insert(Gtk.SeparatorToolItem(), 3)
        
        # Refresh button
        refresh_button = Gtk.ToolButton(stock_id=Gtk.STOCK_REFRESH)
        refresh_button.set_tooltip_text("Reload from fstab")
        refresh_button.connect("clicked", self.on_local_refresh_clicked)
        toolbar.insert(refresh_button, 4)
        
        # Test mount button
        self.local_test_button = Gtk.ToolButton(stock_id=Gtk.STOCK_EXECUTE)
        self.local_test_button.set_tooltip_text("Test mount selected entry")
        self.local_test_button.set_sensitive(False)
        self.local_test_button.connect("clicked", self.on_local_test_clicked)
        toolbar.insert(self.local_test_button, 5)
        
        toolbar.insert(Gtk.SeparatorToolItem(), 6)
        
        # Reload/Apply mounts button
        reload_button = Gtk.ToolButton(stock_id=Gtk.STOCK_APPLY)
        reload_button.set_tooltip_text("Apply changes - reload all mounts from fstab")
        reload_button.connect("clicked", self.on_reload_mounts_clicked)
        toolbar.insert(reload_button, 7)
        
        # Info box
        info_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        info_icon = Gtk.Image.new_from_icon_name("dialog-information", Gtk.IconSize.BUTTON)
        info_box.pack_start(info_icon, False, False, 0)
        info_label = Gtk.Label(label="<i>Configure local partitions to mount without password using 'user' and 'noauto' options</i>")
        info_label.set_use_markup(True)
        info_label.set_line_wrap(True)
        info_box.pack_start(info_label, True, True, 0)
        vbox.pack_start(info_box, False, False, 0)
        
        # List view with scrolling
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_vexpand(True)
        vbox.pack_start(scrolled, True, True, 0)
        
        # Create list store: device, mountpoint, fstype, options, entry_object
        self.local_liststore = Gtk.ListStore(str, str, str, str, object)
        
        self.local_treeview = Gtk.TreeView(model=self.local_liststore)
        
        # Device column
        renderer = Gtk.CellRendererText()
        column = Gtk.TreeViewColumn("Device", renderer, text=0)
        column.set_resizable(True)
        column.set_min_width(250)
        self.local_treeview.append_column(column)
        
        # Mount point column
        renderer = Gtk.CellRendererText()
        column = Gtk.TreeViewColumn("Mount Point", renderer, text=1)
        column.set_resizable(True)
        column.set_min_width(150)
        self.local_treeview.append_column(column)
        
        # Filesystem type column
        renderer = Gtk.CellRendererText()
        column = Gtk.TreeViewColumn("Type", renderer, text=2)
        column.set_resizable(True)
        column.set_min_width(80)
        self.local_treeview.append_column(column)
        
        # Options column
        renderer = Gtk.CellRendererText()
        renderer.set_property("ellipsize", Pango.EllipsizeMode.END)
        column = Gtk.TreeViewColumn("Options", renderer, text=3)
        column.set_resizable(True)
        column.set_expand(True)
        self.local_treeview.append_column(column)
        
        # Selection handling
        self.local_selection = self.local_treeview.get_selection()
        self.local_selection.connect("changed", self.on_local_selection_changed)
        
        scrolled.add(self.local_treeview)
        
        return vbox
    
    def show_warning_not_root(self):
        """Show warning that app should run as root"""
        dialog = Gtk.MessageDialog(
            transient_for=self,
            flags=0,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.OK,
            text="Root Privileges Required"
        )
        dialog.format_secondary_text(
            "This application requires root privileges to edit /etc/fstab.\n"
            "Please run with: sudo python3 samba_mount_manager.py\n\n"
            "You can view existing mounts but cannot make changes."
        )
        dialog.run()
        dialog.destroy()
    
    def load_samba_mounts(self):
        """Load Samba mounts from fstab"""
        self.samba_liststore.clear()
        try:
            entries = FstabManager.get_cifs_entries()
            for entry in entries:
                self.samba_liststore.append([
                    entry.device,
                    entry.mountpoint,
                    entry.options,
                    entry
                ])
            self.update_status(f"Loaded {len(entries)} Samba mount(s)")
        except Exception as e:
            self.show_error(f"Error loading Samba mounts: {str(e)}")
    
    def load_local_mounts(self):
        """Load local partition mounts from fstab"""
        self.local_liststore.clear()
        try:
            entries = FstabManager.get_local_entries()
            for entry in entries:
                self.local_liststore.append([
                    entry.device,
                    entry.mountpoint,
                    entry.fstype,
                    entry.options,
                    entry
                ])
            self.update_status(f"Loaded {len(entries)} local partition mount(s)")
        except Exception as e:
            self.show_error(f"Error loading local mounts: {str(e)}")
    
    def on_samba_selection_changed(self, selection):
        """Handle Samba mount selection changes"""
        model, treeiter = selection.get_selected()
        has_selection = treeiter is not None
        self.samba_edit_button.set_sensitive(has_selection)
        self.samba_delete_button.set_sensitive(has_selection)
        self.samba_test_button.set_sensitive(has_selection)
    
    def on_local_selection_changed(self, selection):
        """Handle local mount selection changes"""
        model, treeiter = selection.get_selected()
        has_selection = treeiter is not None
        self.local_edit_button.set_sensitive(has_selection)
        self.local_delete_button.set_sensitive(has_selection)
        self.local_test_button.set_sensitive(has_selection)
    
    def on_samba_add_clicked(self, button):
        """Add new Samba mount"""
        if os.geteuid() != 0:
            self.show_error("Root privileges required to add mounts")
            return
            
        dialog = MountDialog(self)
        response = dialog.run()
        
        if response == Gtk.ResponseType.OK:
            valid, msg = dialog.validate()
            if not valid:
                dialog.destroy()
                self.show_error(msg)
                return
                
            new_entry = dialog.get_entry()
            
            # Create mount point directory if needed
            try:
                Path(new_entry.mountpoint).mkdir(parents=True, exist_ok=True)
            except Exception as e:
                dialog.destroy()
                self.show_error(f"Error creating mount point: {str(e)}")
                return
            
            # Read all entries, add new one, write back
            try:
                all_entries = FstabManager.read_fstab()
                all_entries.append(new_entry)
                success, backup = FstabManager.write_fstab(all_entries)
                self.update_status(f"Added Samba mount. Backup: {backup}")
                self.load_samba_mounts()
            except Exception as e:
                self.show_error(f"Error adding mount: {str(e)}")
        
        dialog.destroy()
    
    def on_local_add_clicked(self, button):
        """Add new local partition mount"""
        if os.geteuid() != 0:
            self.show_error("Root privileges required to add mounts")
            return
            
        dialog = LocalPartitionDialog(self)
        response = dialog.run()
        
        if response == Gtk.ResponseType.OK:
            valid, msg = dialog.validate()
            if not valid:
                dialog.destroy()
                self.show_error(msg)
                return
                
            new_entry = dialog.get_entry()
            
            # Create mount point directory if needed
            try:
                Path(new_entry.mountpoint).mkdir(parents=True, exist_ok=True)
            except Exception as e:
                dialog.destroy()
                self.show_error(f"Error creating mount point: {str(e)}")
                return
            
            # Read all entries, add new one, write back
            try:
                all_entries = FstabManager.read_fstab()
                all_entries.append(new_entry)
                success, backup = FstabManager.write_fstab(all_entries)
                self.update_status(f"Added local partition mount. Backup: {backup}")
                self.load_local_mounts()
            except Exception as e:
                self.show_error(f"Error adding mount: {str(e)}")
        
        dialog.destroy()
    
    def on_samba_edit_clicked(self, button):
        """Edit selected Samba mount"""
        if os.geteuid() != 0:
            self.show_error("Root privileges required to edit mounts")
            return
            
        model, treeiter = self.samba_selection.get_selected()
        if not treeiter:
            return
        
        entry = model[treeiter][3]
        dialog = MountDialog(self, entry)
        response = dialog.run()
        
        if response == Gtk.ResponseType.OK:
            valid, msg = dialog.validate()
            if not valid:
                dialog.destroy()
                self.show_error(msg)
                return
                
            updated_entry = dialog.get_entry()
            
            # Create mount point directory if needed
            try:
                Path(updated_entry.mountpoint).mkdir(parents=True, exist_ok=True)
            except Exception as e:
                dialog.destroy()
                self.show_error(f"Error creating mount point: {str(e)}")
                return
            
            # Read all entries, replace the matching one, write back
            try:
                all_entries = FstabManager.read_fstab()
                # Find and replace the entry
                for i, e in enumerate(all_entries):
                    if not e.is_comment and e.device == entry.device and e.mountpoint == entry.mountpoint:
                        all_entries[i] = updated_entry
                        break
                
                success, backup = FstabManager.write_fstab(all_entries)
                self.update_status(f"Updated Samba mount. Backup: {backup}")
                self.load_samba_mounts()
            except Exception as e:
                self.show_error(f"Error updating mount: {str(e)}")
        
        dialog.destroy()
    
    def on_local_edit_clicked(self, button):
        """Edit selected local partition mount"""
        if os.geteuid() != 0:
            self.show_error("Root privileges required to edit mounts")
            return
            
        model, treeiter = self.local_selection.get_selected()
        if not treeiter:
            return
        
        entry = model[treeiter][4]
        dialog = LocalPartitionDialog(self, entry)
        response = dialog.run()
        
        if response == Gtk.ResponseType.OK:
            valid, msg = dialog.validate()
            if not valid:
                dialog.destroy()
                self.show_error(msg)
                return
                
            updated_entry = dialog.get_entry()
            
            # Create mount point directory if needed
            try:
                Path(updated_entry.mountpoint).mkdir(parents=True, exist_ok=True)
            except Exception as e:
                dialog.destroy()
                self.show_error(f"Error creating mount point: {str(e)}")
                return
            
            # Read all entries, replace the matching one, write back
            try:
                all_entries = FstabManager.read_fstab()
                # Find and replace the entry
                for i, e in enumerate(all_entries):
                    if not e.is_comment and e.device == entry.device and e.mountpoint == entry.mountpoint:
                        all_entries[i] = updated_entry
                        break
                
                success, backup = FstabManager.write_fstab(all_entries)
                self.update_status(f"Updated local partition mount. Backup: {backup}")
                self.load_local_mounts()
            except Exception as e:
                self.show_error(f"Error updating mount: {str(e)}")
        
        dialog.destroy()
    
    def on_samba_delete_clicked(self, button):
        """Delete selected Samba mount"""
        if os.geteuid() != 0:
            self.show_error("Root privileges required to delete mounts")
            return
            
        model, treeiter = self.samba_selection.get_selected()
        if not treeiter:
            return
        
        entry = model[treeiter][3]
        
        # Confirm deletion
        dialog = Gtk.MessageDialog(
            transient_for=self,
            flags=0,
            message_type=Gtk.MessageType.QUESTION,
            buttons=Gtk.ButtonsType.YES_NO,
            text="Delete Mount?"
        )
        dialog.format_secondary_text(
            f"Are you sure you want to remove this mount?\n\n"
            f"Server: {entry.device}\n"
            f"Mount Point: {entry.mountpoint}"
        )
        response = dialog.run()
        dialog.destroy()
        
        if response == Gtk.ResponseType.YES:
            try:
                all_entries = FstabManager.read_fstab()
                # Remove the matching entry
                all_entries = [e for e in all_entries 
                             if e.is_comment or not (e.device == entry.device and e.mountpoint == entry.mountpoint)]
                
                success, backup = FstabManager.write_fstab(all_entries)
                self.update_status(f"Deleted Samba mount. Backup: {backup}")
                self.load_samba_mounts()
            except Exception as e:
                self.show_error(f"Error deleting mount: {str(e)}")
    
    def on_local_delete_clicked(self, button):
        """Delete selected local partition mount"""
        if os.geteuid() != 0:
            self.show_error("Root privileges required to delete mounts")
            return
            
        model, treeiter = self.local_selection.get_selected()
        if not treeiter:
            return
        
        entry = model[treeiter][4]
        
        # Confirm deletion
        dialog = Gtk.MessageDialog(
            transient_for=self,
            flags=0,
            message_type=Gtk.MessageType.QUESTION,
            buttons=Gtk.ButtonsType.YES_NO,
            text="Delete Mount?"
        )
        dialog.format_secondary_text(
            f"Are you sure you want to remove this mount?\n\n"
            f"Device: {entry.device}\n"
            f"Mount Point: {entry.mountpoint}"
        )
        response = dialog.run()
        dialog.destroy()
        
        if response == Gtk.ResponseType.YES:
            try:
                all_entries = FstabManager.read_fstab()
                # Remove the matching entry
                all_entries = [e for e in all_entries 
                             if e.is_comment or not (e.device == entry.device and e.mountpoint == entry.mountpoint)]
                
                success, backup = FstabManager.write_fstab(all_entries)
                self.update_status(f"Deleted local partition mount. Backup: {backup}")
                self.load_local_mounts()
            except Exception as e:
                self.show_error(f"Error deleting mount: {str(e)}")
    
    def on_samba_refresh_clicked(self, button):
        """Reload Samba mounts from fstab"""
        self.load_samba_mounts()
    
    def on_local_refresh_clicked(self, button):
        """Reload local mounts from fstab"""
        self.load_local_mounts()
    
    def on_samba_test_clicked(self, button):
        """Test mount the selected Samba entry"""
        model, treeiter = self.samba_selection.get_selected()
        if not treeiter:
            return
        
        entry = model[treeiter][3]
        
        dialog = Gtk.MessageDialog(
            transient_for=self,
            flags=0,
            message_type=Gtk.MessageType.INFO,
            buttons=Gtk.ButtonsType.CLOSE,
            text="Testing Mount..."
        )
        dialog.format_secondary_text("Attempting to mount. This may take a moment...")
        dialog.show_all()
        
        # Process events to show dialog
        while Gtk.events_pending():
            Gtk.main_iteration()
        
        success, message = FstabManager.test_mount(entry)
        dialog.destroy()
        
        if success:
            self.show_info(f"Mount successful!\n\nYou can now access the share at:\n{entry.mountpoint}")
        else:
            self.show_error(f"Mount failed:\n\n{message}")
    
    def on_local_test_clicked(self, button):
        """Test mount the selected local partition entry"""
        model, treeiter = self.local_selection.get_selected()
        if not treeiter:
            return
        
        entry = model[treeiter][4]
        
        dialog = Gtk.MessageDialog(
            transient_for=self,
            flags=0,
            message_type=Gtk.MessageType.INFO,
            buttons=Gtk.ButtonsType.CLOSE,
            text="Testing Mount..."
        )
        dialog.format_secondary_text("Attempting to mount. This may take a moment...")
        dialog.show_all()
        
        # Process events to show dialog
        while Gtk.events_pending():
            Gtk.main_iteration()
        
        success, message = FstabManager.test_mount(entry)
        dialog.destroy()
        
        if success:
            self.show_info(f"Mount successful!\n\nYou can now access the partition at:\n{entry.mountpoint}")
        else:
            self.show_error(f"Mount failed:\n\n{message}")
    
    def on_reload_mounts_clicked(self, button):
        """Reload all mounts from fstab"""
        if os.geteuid() != 0:
            self.show_error("Root privileges required to reload mounts")
            return
        
        # Confirm action
        dialog = Gtk.MessageDialog(
            transient_for=self,
            flags=0,
            message_type=Gtk.MessageType.QUESTION,
            buttons=Gtk.ButtonsType.YES_NO,
            text="Apply Mount Changes?"
        )
        dialog.format_secondary_text(
            "This will run 'mount -a' to mount all entries in fstab that aren't already mounted.\n\n"
            "This applies your changes without rebooting.\n\n"
            "Continue?"
        )
        response = dialog.run()
        dialog.destroy()
        
        if response != Gtk.ResponseType.YES:
            return
        
        # Show progress dialog
        progress_dialog = Gtk.MessageDialog(
            transient_for=self,
            flags=0,
            message_type=Gtk.MessageType.INFO,
            buttons=Gtk.ButtonsType.NONE,
            text="Applying Changes..."
        )
        progress_dialog.format_secondary_text("Running mount -a...")
        progress_dialog.show_all()
        
        # Process events to show dialog
        while Gtk.events_pending():
            Gtk.main_iteration()
        
        try:
            # Run mount -a to mount all fstab entries
            result = subprocess.run(
                ['mount', '-a'],
                capture_output=True,
                text=True,
                timeout=30
            )
            
            progress_dialog.destroy()
            
            if result.returncode == 0:
                message = "Mount operation completed successfully!"
                if result.stdout:
                    message += f"\n\nOutput:\n{result.stdout}"
                self.show_info(message)
                self.update_status("Mounts reloaded successfully")
            else:
                error_msg = "Mount operation completed with errors."
                if result.stderr:
                    error_msg += f"\n\nErrors:\n{result.stderr}"
                if result.stdout:
                    error_msg += f"\n\nOutput:\n{result.stdout}"
                self.show_error(error_msg)
                
        except subprocess.TimeoutExpired:
            progress_dialog.destroy()
            self.show_error("Mount operation timed out after 30 seconds.\n\nSome mounts may have failed.")
        except Exception as e:
            progress_dialog.destroy()
            self.show_error(f"Error running mount command:\n\n{str(e)}")
    
    def update_status(self, message):
        """Update status bar"""
        context_id = self.statusbar.get_context_id("main")
        self.statusbar.push(context_id, message)
    
    def show_error(self, message):
        """Show error dialog"""
        dialog = Gtk.MessageDialog(
            transient_for=self,
            flags=0,
            message_type=Gtk.MessageType.ERROR,
            buttons=Gtk.ButtonsType.OK,
            text="Error"
        )
        dialog.format_secondary_text(message)
        dialog.run()
        dialog.destroy()
    
    def show_info(self, message):
        """Show info dialog"""
        dialog = Gtk.MessageDialog(
            transient_for=self,
            flags=0,
            message_type=Gtk.MessageType.INFO,
            buttons=Gtk.ButtonsType.OK,
            text="Success"
        )
        dialog.format_secondary_text(message)
        dialog.run()
        dialog.destroy()

def main():
    app = SambaMountManager()
    app.connect("destroy", Gtk.main_quit)
    Gtk.main()

if __name__ == "__main__":
    main()
