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
    """Dialog for browsing SMB network servers and shares"""
    
    def __init__(self, parent, shared_credentials=None, shared_servers=None):
        super().__init__(title="Browse Network Shares", parent=parent, flags=0)
        self.add_buttons(
            Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL,
            Gtk.STOCK_OK, Gtk.ResponseType.OK
        )
        
        self.set_default_size(700, 550)
        self.selected_path = None
        self.selected_server = None  # Track server for selected path
        # Use shared credentials from parent if provided, otherwise create new dict
        self.server_credentials = shared_credentials if shared_credentials is not None else {}
        self.current_view = "servers"  # "servers" or "shares"
        self.current_server = None  # Track which server's shares we're viewing
        # Use shared servers list from parent if provided
        self.discovered_servers = shared_servers if shared_servers is not None else []
        
        box = self.get_content_area()
        box.set_spacing(10)
        box.set_margin_start(10)
        box.set_margin_end(10)
        box.set_margin_top(10)
        box.set_margin_bottom(10)
        
        # Toolbar for actions
        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        
        # Back button (initially hidden)
        self.back_btn = Gtk.Button(label="← Back to Servers")
        self.back_btn.connect("clicked", self.on_back_to_servers)
        self.back_btn.set_no_show_all(True)
        toolbar.pack_start(self.back_btn, False, False, 0)
        
        toolbar.pack_start(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 0)
        
        scan_btn = Gtk.Button(label="Scan Network")
        scan_btn.connect("clicked", self.on_scan_network)
        toolbar.pack_start(scan_btn, False, False, 0)
        
        toolbar.pack_start(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 0)
        
        server_label = Gtk.Label(label="Server:")
        self.server_entry = Gtk.Entry()
        self.server_entry.set_placeholder_text("server or IP")
        self.server_entry.set_width_chars(20)
        add_server_btn = Gtk.Button(label="Add Server")
        add_server_btn.connect("clicked", self.on_add_server)
        
        import_creds_btn = Gtk.Button(label="Import Credentials...")
        import_creds_btn.connect("clicked", self.on_import_credentials)
        
        toolbar.pack_start(server_label, False, False, 0)
        toolbar.pack_start(self.server_entry, False, False, 0)
        toolbar.pack_start(add_server_btn, False, False, 0)
        toolbar.pack_start(import_creds_btn, False, False, 0)
        
        box.pack_start(toolbar, False, False, 0)
        
        # ListStore for either servers OR shares
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_vexpand(True)
        
        # ListStore columns: name, path, icon, type ("server" or "share")
        self.store = Gtk.ListStore(str, str, str, str)
        self.treeview = Gtk.TreeView(model=self.store)
        self.treeview.set_headers_visible(True)
        
        # Name column with icon
        column = Gtk.TreeViewColumn("Name")
        icon_renderer = Gtk.CellRendererPixbuf()
        text_renderer = Gtk.CellRendererText()
        column.pack_start(icon_renderer, False)
        column.pack_start(text_renderer, True)
        column.add_attribute(icon_renderer, "icon-name", 2)
        column.add_attribute(text_renderer, "text", 0)
        column.set_resizable(True)
        column.set_expand(True)
        self.treeview.append_column(column)
        
        # Path column
        renderer = Gtk.CellRendererText()
        column = Gtk.TreeViewColumn("Path", renderer, text=1)
        column.set_resizable(True)
        column.set_expand(True)
        self.treeview.append_column(column)
        
        self.treeview.connect("row-activated", self.on_row_activated)
        
        # Allow selecting items
        selection = self.treeview.get_selection()
        selection.connect("changed", self.on_selection_changed)
        
        scrolled.add(self.treeview)
        box.pack_start(scrolled, True, True, 0)
        
        # Selected path display
        path_frame = Gtk.Frame(label="Selected Path")
        path_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        path_box.set_margin_start(10)
        path_box.set_margin_end(10)
        path_box.set_margin_top(5)
        path_box.set_margin_bottom(5)
        
        self.path_entry = Gtk.Entry()
        self.path_entry.set_placeholder_text("//server/share or //server/share/folder")
        path_box.pack_start(self.path_entry, True, True, 0)
        
        path_frame.add(path_box)
        box.pack_start(path_frame, False, False, 0)
        
        # Status bar
        self.status_label = Gtk.Label()
        self.status_label.set_xalign(0)
        self.status_label.set_markup("<i>Click 'Scan Network' to discover servers or enter a server manually. Double-click a server to view shares.</i>")
        box.pack_start(self.status_label, False, False, 0)
        
        # Initialize with discovered servers if any
        if self.discovered_servers:
            for server in self.discovered_servers:
                self.store.append([server, f"//{server}", "network-server", "server"])
            self.status_label.set_markup(f"<span foreground='green'>{len(self.discovered_servers)} server(s) available. Double-click to view shares.</span>")
        
        self.show_all()
    
    def on_back_to_servers(self, button):
        """Go back to server list view"""
        self.current_view = "servers"
        self.current_server = None
        self.back_btn.hide()
        self.store.clear()
        
        # Repopulate with discovered servers
        if self.discovered_servers:
            for server in self.discovered_servers:
                self.store.append([server, f"//{server}", "network-server", "server"])
            self.status_label.set_markup(f"<span foreground='green'>{len(self.discovered_servers)} server(s) available. Double-click to view shares.</span>")
        else:
            self.status_label.set_markup("<i>Click 'Scan Network' to discover servers or enter a server manually.</i>")
    
    def _get_server_from_path(self, path):
        """Extract server name from a path like //server/share/folder"""
        if path.startswith('//'):
            parts = path[2:].split('/', 1)
            if parts:
                return parts[0]
        return None
    
    def _prompt_for_credentials(self, server, retry=False):
        """Show dialog to prompt for credentials"""
        dialog = Gtk.Dialog(
            title=f"Authentication Required for {server}",
            parent=self,
            flags=0
        )
        dialog.add_buttons(
            Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL,
            "Test", Gtk.ResponseType.APPLY,
            Gtk.STOCK_OK, Gtk.ResponseType.OK
        )
        
        if retry:
            msg_label = Gtk.Label()
            msg_label.set_markup(f"<b>Access denied for {server}</b>\nPlease enter valid credentials.")
        else:
            msg_label = Gtk.Label()
            msg_label.set_markup(f"<b>Authentication Required for {server}</b>\nThis server requires authentication.")
        
        msg_label.set_margin_top(10)
        msg_label.set_margin_bottom(10)
        
        content_area = dialog.get_content_area()
        content_area.pack_start(msg_label, False, False, 0)
        
        grid = Gtk.Grid()
        grid.set_column_spacing(10)
        grid.set_row_spacing(10)
        grid.set_margin_start(10)
        grid.set_margin_end(10)
        grid.set_margin_bottom(10)
        
        user_label = Gtk.Label(label="Username:", xalign=0)
        username_entry = Gtk.Entry()
        username_entry.set_placeholder_text("username or DOMAIN\\username")
        username_entry.set_width_chars(30)
        username_entry.set_activates_default(True)
        
        # Pre-fill with existing credentials if any
        if server in self.server_credentials:
            username_entry.set_text(self.server_credentials[server].get('username', ''))
        
        grid.attach(user_label, 0, 0, 1, 1)
        grid.attach(username_entry, 1, 0, 1, 1)
        
        pass_label = Gtk.Label(label="Password:", xalign=0)
        password_entry = Gtk.Entry()
        password_entry.set_visibility(False)
        password_entry.set_placeholder_text("password")
        password_entry.set_width_chars(30)
        password_entry.set_activates_default(True)
        
        if server in self.server_credentials:
            password_entry.set_text(self.server_credentials[server].get('password', ''))
        
        grid.attach(pass_label, 0, 1, 1, 1)
        grid.attach(password_entry, 1, 1, 1, 1)
        
        # Test result label
        test_result_label = Gtk.Label()
        test_result_label.set_xalign(0)
        test_result_label.set_margin_top(5)
        grid.attach(test_result_label, 0, 2, 2, 1)
        
        content_area.pack_start(grid, True, True, 0)
        
        info_label = Gtk.Label()
        info_label.set_markup("<small><i>Tip: Click 'Test' to verify credentials before saving</i></small>")
        info_label.set_xalign(0)
        info_label.set_margin_start(10)
        info_label.set_margin_end(10)
        info_label.set_margin_bottom(10)
        content_area.pack_start(info_label, False, False, 0)
        
        dialog.show_all()
        dialog.set_default_response(Gtk.ResponseType.OK)
        
        while True:
            response = dialog.run()
            username = username_entry.get_text().strip()
            password = password_entry.get_text().strip()
            
            if response == Gtk.ResponseType.APPLY:  # Test button
                if not username:
                    test_result_label.set_markup("<span foreground='red'>Please enter a username</span>")
                    continue
                
                test_result_label.set_markup("<span foreground='blue'>Testing credentials...</span>")
                while Gtk.events_pending():
                    Gtk.main_iteration()
                
                # Test the credentials
                success, error = self._test_credentials(server, username, password)
                if success:
                    test_result_label.set_markup("<span foreground='green'>✓ Credentials are valid!</span>")
                else:
                    test_result_label.set_markup(f"<span foreground='red'>✗ Failed: {error}</span>")
                continue
            elif response == Gtk.ResponseType.OK:
                if username:
                    dialog.destroy()
                    return username, password
                else:
                    test_result_label.set_markup("<span foreground='red'>Username is required</span>")
                    continue
            else:
                dialog.destroy()
                return None, None
    
    def _test_credentials(self, server, username, password):
        """Test if credentials work for a server"""
        import tempfile
        cred_file = None
        
        try:
            # Parse domain from username if present
            domain = None
            actual_username = username
            if '\\' in username:
                domain, actual_username = username.split('\\', 1)
            elif '/' in username:
                domain, actual_username = username.split('/', 1)
            
            # Use credentials file for safety with special characters
            fd, cred_file = tempfile.mkstemp(prefix='smb_test_', suffix='.cred', text=True)
            with os.fdopen(fd, 'w') as f:
                if domain:
                    f.write(f"domain={domain}\n")
                f.write(f"username={actual_username}\n")
                if password:
                    f.write(f"password={password}\n")
            
            # Try with -I flag for better resolution
            result = subprocess.run(
                ['smbclient', '-L', server, '-I', server, '-A', cred_file],
                capture_output=True,
                text=True,
                timeout=10
            )
            
            if result.returncode == 0:
                return True, None
            else:
                # Parse error message
                error_output = result.stderr + result.stdout
                if 'NT_STATUS_LOGON_FAILURE' in error_output:
                    return False, "Invalid username or password"
                elif 'NT_STATUS_ACCESS_DENIED' in error_output:
                    return False, "Access denied"
                elif 'NT_STATUS_ACCOUNT_LOCKED_OUT' in error_output:
                    return False, "Account locked out"
                elif 'NT_STATUS_NOT_FOUND' in error_output or 'NT_STATUS_BAD_NETWORK_NAME' in error_output:
                    # Server name issue - check existing mounts
                    hint = self._get_server_name_hint(server)
                    if hint:
                        return False, f"Server not found. Did you mean '{hint}'?"
                    else:
                        return False, f"Server '{server}' not found. Try IP address or check name spelling/case."
                elif error_output:
                    # Show actual error
                    error_lines = [l for l in error_output.split('\n') if l.strip() and not l.startswith('WARNING')]
                    if error_lines:
                        return False, f"{error_lines[0][:80]}"
                return False, f"Failed (code {result.returncode})"
        except subprocess.TimeoutExpired:
            return False, "Connection timeout"
        except Exception as e:
            return False, str(e)
        finally:
            if cred_file:
                self._cleanup_cred_file(cred_file)
    
    def _get_server_name_hint(self, attempted_server):
        """Check existing mounts for similar server names"""
        try:
            entries = FstabManager.get_cifs_entries()
            attempted_lower = attempted_server.lower()
            
            for entry in entries:
                if entry.device.startswith('//'):
                    existing_server = entry.device[2:].split('/')[0]
                    if existing_server.lower() == attempted_lower and existing_server != attempted_server:
                        # Found same server with different case
                        return existing_server
        except:
            pass
        return None
    
    def _get_auth_params(self, server):
        """Get authentication parameters for a specific server"""
        if server in self.server_credentials:
            creds = self.server_credentials[server]
            username = creds.get('username', '')
            password = creds.get('password', '')
            
            if username:
                import tempfile
                # Always use credentials file for consistency with main dialog
                # Parse domain from username if present
                domain = None
                actual_username = username
                if '\\' in username:
                    domain, actual_username = username.split('\\', 1)
                elif '/' in username:
                    domain, actual_username = username.split('/', 1)
                
                # Create a temporary credentials file
                fd, cred_file = tempfile.mkstemp(prefix='smb_', suffix='.cred', text=True)
                try:
                    with os.fdopen(fd, 'w') as f:
                        if domain:
                            f.write(f"domain={domain}\n")
                        f.write(f"username={actual_username}\n")
                        if password:
                            f.write(f"password={password}\n")
                    return ['-A', cred_file], True, cred_file
                except:
                    os.close(fd)
                    if os.path.exists(cred_file):
                        os.unlink(cred_file)
                    # Fallback to command line
                    return ['-U', f'{username}%{password}'] if password else ['-U', username], True, None
        
        # Try anonymous by default
        return ['-N'], False, None
    
    def _cleanup_cred_file(self, cred_file):
        """Clean up temporary credentials file"""
        if cred_file and os.path.exists(cred_file):
            try:
                os.unlink(cred_file)
            except:
                pass
    
    def on_scan_network(self, button):
        """Scan network for SMB servers"""
        self.status_label.set_markup("<i>Scanning network for SMB servers...</i>")
        button.set_sensitive(False)
        
        def scan_thread():
            servers = []
            
            # First, get servers from existing mounts (they have correct names)
            try:
                entries = FstabManager.get_cifs_entries()
                for entry in entries:
                    if entry.device.startswith('//'):
                        server = entry.device[2:].split('/')[0]
                        if server and server not in servers:
                            servers.append(server)
            except:
                pass
            
            # Then try discovery tools
            discovered = []
            
            # Try using smbtree
            try:
                result = subprocess.run(
                    ['smbtree', '-N', '-D'],
                    capture_output=True,
                    text=True,
                    timeout=15
                )
                
                if result.returncode == 0:
                    discovered = self._parse_smbtree(result.stdout)
            except:
                pass
            
            # Try using nmblookup to find servers
            if not discovered:
                try:
                    result = subprocess.run(
                        ['nmblookup', '-M', '--', '-'],
                        capture_output=True,
                        text=True,
                        timeout=10
                    )
                    
                    if result.returncode == 0:
                        for line in result.stdout.split('\n'):
                            parts = line.split()
                            if len(parts) >= 1 and not line.startswith('querying'):
                                ip = parts[0]
                                try:
                                    hostname_result = subprocess.run(
                                        ['nmblookup', '-A', ip],
                                        capture_output=True,
                                        text=True,
                                        timeout=5
                                    )
                                    hostname = self._extract_hostname(hostname_result.stdout)
                                    if hostname:
                                        discovered.append(hostname)
                                except:
                                    discovered.append(ip)
                except:
                    pass
            
            # Try avahi-browse for modern networks
            if not discovered:
                try:
                    result = subprocess.run(
                        ['avahi-browse', '-t', '-r', '_smb._tcp', '--resolve', '-p'],
                        capture_output=True,
                        text=True,
                        timeout=10
                    )
                    
                    if result.returncode == 0:
                        for line in result.stdout.split('\n'):
                            if line.startswith('='):
                                parts = line.split(';')
                                if len(parts) > 3:
                                    hostname = parts[3]
                                    if hostname not in discovered:
                                        discovered.append(hostname)
                except:
                    pass
            
            # Merge discovered with existing, preferring .local names and removing duplicates
            all_servers = {}
            
            def normalize_server(name):
                """Normalize server name for comparison - strip .local and lowercase"""
                normalized = name.lower()
                if normalized.endswith('.local'):
                    normalized = normalized[:-6]  # Remove .local suffix
                return normalized
            
            # Add existing servers (from fstab) first - they're known to work
            for server in servers:
                key = normalize_server(server)
                if key not in all_servers:
                    all_servers[key] = server
                elif '.local' in server and '.local' not in all_servers[key]:
                    # Replace with .local version if we found one
                    all_servers[key] = server
            
            # Add discovered servers, but prefer .local versions
            for disc_server in discovered:
                key = normalize_server(disc_server)
                
                if key not in all_servers:
                    # New server
                    all_servers[key] = disc_server
                else:
                    # Already exists - prefer .local version or longer/more complete name
                    existing = all_servers[key]
                    
                    # Strongly prefer .local names
                    if '.local' in disc_server and '.local' not in existing:
                        all_servers[key] = disc_server
                    elif '.local' not in disc_server and '.local' in existing:
                        # Keep existing .local version
                        pass
                    elif len(disc_server) > len(existing):
                        # Both have or don't have .local, prefer longer
                        all_servers[key] = disc_server
            
            # Convert back to list
            final_servers = list(all_servers.values())
            
            GLib.idle_add(self._scan_complete, final_servers, button)
        
        self.store.clear()
        thread = threading.Thread(target=scan_thread)
        thread.daemon = True
        thread.start()
    
    def _scan_complete(self, servers, button):
        """Called when network scan completes"""
        button.set_sensitive(True)
        self.store.clear()
        
        if servers:
            # Store the servers and display them
            self.discovered_servers = servers
            for server in servers:
                self.store.append([server, f"//{server}", "network-server", "server"])
            self.status_label.set_markup(f"<span foreground='green'>Found {len(servers)} server(s). Double-click a server to view shares.</span>")
        else:
            self.discovered_servers = []
            self.status_label.set_markup("<span foreground='orange'>No servers found. Try entering a server name manually.</span>")
        
        return False
    
    def _parse_smbtree(self, output):
        """Parse smbtree output to extract server names"""
        servers = []
        for line in output.split('\n'):
            line = line.strip()
            if line and not line.startswith('\\\\') and not line.startswith('WORKGROUP'):
                if '\\\\' in line:
                    server = line.split('\\\\')[1].split('\\')[0]
                    if server and server not in servers:
                        servers.append(server)
        return servers
    
    def _extract_hostname(self, nmblookup_output):
        """Extract hostname from nmblookup -A output"""
        for line in nmblookup_output.split('\n'):
            if '<00>' in line and 'GROUP' not in line:
                parts = line.split()
                if parts:
                    return parts[0]
        return None
    
    def on_add_server(self, button):
        """Add a server manually"""
        server = self.server_entry.get_text().strip()
        if not server:
            self.status_label.set_markup("<span foreground='red'>Please enter a server name</span>")
            return
        
        # Check against existing mounts for case-sensitive match
        hint = self._get_server_name_hint(server)
        if hint:
            # Show warning about case mismatch
            dialog = Gtk.MessageDialog(
                transient_for=self,
                flags=0,
                message_type=Gtk.MessageType.QUESTION,
                buttons=Gtk.ButtonsType.YES_NO,
                text=f"Server Name Case Mismatch"
            )
            dialog.format_secondary_text(
                f"You entered: {server}\n"
                f"Found in existing mounts: {hint}\n\n"
                f"Use '{hint}' instead (recommended)?"
            )
            response = dialog.run()
            dialog.destroy()
            
            if response == Gtk.ResponseType.YES:
                server = hint
        
        # Add server to list
        if server not in self.discovered_servers:
            self.discovered_servers.append(server)
        self.store.append([server, f"//{server}", "network-server", "server"])
        self.status_label.set_markup(f"<span foreground='green'>Added {server}. Double-click to view shares.</span>")
        self.server_entry.set_text("")
    
    def on_import_credentials(self, button):
        """Import credentials from existing fstab mounts"""
        try:
            from mount_manager import FstabManager
            entries = FstabManager.get_cifs_entries()
            
            if not entries:
                dialog = Gtk.MessageDialog(
                    transient_for=self,
                    flags=0,
                    message_type=Gtk.MessageType.INFO,
                    buttons=Gtk.ButtonsType.OK,
                    text="No Existing Mounts Found"
                )
                dialog.format_secondary_text("There are no CIFS/SMB mounts in /etc/fstab to import credentials from.")
                dialog.run()
                dialog.destroy()
                return
            
            # Create selection dialog
            dialog = Gtk.Dialog(
                title="Import Credentials from Existing Mount",
                parent=self,
                flags=0
            )
            dialog.add_buttons(
                Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL,
                Gtk.STOCK_OK, Gtk.ResponseType.OK
            )
            dialog.set_default_size(600, 300)
            
            box = dialog.get_content_area()
            box.set_spacing(10)
            box.set_margin_start(10)
            box.set_margin_end(10)
            box.set_margin_top(10)
            box.set_margin_bottom(10)
            
            label = Gtk.Label(label="Select a mount to import credentials from:")
            label.set_xalign(0)
            box.pack_start(label, False, False, 0)
            
            scrolled = Gtk.ScrolledWindow()
            scrolled.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
            scrolled.set_min_content_height(200)
            
            store = Gtk.ListStore(str, str, str, object)  # Device, Mount Point, Username, Entry object
            treeview = Gtk.TreeView(model=store)
            
            renderer = Gtk.CellRendererText()
            column = Gtk.TreeViewColumn("Server/Share", renderer, text=0)
            treeview.append_column(column)
            
            column = Gtk.TreeViewColumn("Mount Point", renderer, text=1)
            treeview.append_column(column)
            
            column = Gtk.TreeViewColumn("Username", renderer, text=2)
            treeview.append_column(column)
            
            # Parse entries and add to store
            for entry in entries:
                username = ""
                # Parse options for username
                if entry.options:
                    for opt in entry.options.split(','):
                        if opt.startswith('username='):
                            username = opt.split('=', 1)[1]
                            break
                        elif opt.startswith('credentials='):
                            username = "(from credentials file)"
                            break
                
                store.append([entry.device, entry.mountpoint, username, entry])
            
            scrolled.add(treeview)
            box.pack_start(scrolled, True, True, 0)
            
            dialog.show_all()
            response = dialog.run()
            
            if response == Gtk.ResponseType.OK:
                selection = treeview.get_selection()
                model, treeiter = selection.get_selected()
                if treeiter:
                    entry = model[treeiter][3]
                    # Extract server and credentials
                    if entry.device.startswith('//'):
                        server = entry.device[2:].split('/')[0]
                        username = ""
                        password = ""
                        
                        for opt in entry.options.split(','):
                            if opt.startswith('username='):
                                username = opt.split('=', 1)[1]
                            elif opt.startswith('password='):
                                password = opt.split('=', 1)[1]
                        
                        if username:
                            self.server_credentials[server] = {
                                'username': username,
                                'password': password
                            }
                            self.status_label.set_markup(f"<span foreground='green'>Imported credentials for {server}</span>")
                        else:
                            self.status_label.set_markup(f"<span foreground='orange'>No credentials found in selected mount</span>")
            
            dialog.destroy()
        except Exception as e:
            self.status_label.set_markup(f"<span foreground='red'>Error importing credentials: {str(e)}</span>")
    
    def on_refresh_selected(self, button):
        """Refresh shares for selected server"""
        selection = self.treeview.get_selection()
        model, treeiter = selection.get_selected()
        
        if not treeiter:
            self.status_label.set_markup("<span foreground='red'>Please select an item first</span>")
            return
        
        item_type = model[treeiter][2]
        
        if item_type == "Server":
            server = model[treeiter][0]
            self._load_shares(treeiter, server)
        elif item_type in ["Share", "Folder"]:
            # Get parent until we find the server
            parent = treeiter
            while parent and model[parent][2] != "Server":
                parent = model.iter_parent(parent)
            
            if parent:
                # Reload the selected item
                self._load_item_children(treeiter)
    
    def on_selection_changed(self, selection):
        """Handle selection change to update path entry"""
        model, treeiter = selection.get_selected()
        if treeiter:
            item_type = model[treeiter][3]  # Column 3 is type
            path = model[treeiter][1]  # Column 1 is path
            if item_type == "share":
                self.path_entry.set_text(path)
    
    def on_row_activated(self, treeview, path, column):
        """Handle double-click on row"""
        model = treeview.get_model()
        treeiter = model.get_iter(path)
        item_type = model[treeiter][3]  # Column 3 is type
        
        if item_type == "server":
            # Switch to shares view for this server
            server = model[treeiter][0]  # Column 0 is name
            self.current_view = "shares"
            self.current_server = server
            self.back_btn.show()
            self.store.clear()
            self.status_label.set_markup(f"<span foreground='blue'>Loading shares from {server}...</span>")
            self._load_shares_for_server(server)
        elif item_type == "share":
            # Select this share and store the server for credential retrieval
            share_path = model[treeiter][1]  # Column 1 is path
            self.path_entry.set_text(share_path)
            # Extract and store the server name from the current view
            self.selected_server = self.current_server
            self.response(Gtk.ResponseType.OK)
    
    def _load_shares_for_server(self, server):
        """Load shares for a server and display them in the shares view"""
        def load_thread():
            shares = []
            cred_file = None
            needs_auth = False
            
            try:
                # Get authentication parameters
                auth_params, has_creds, cred_file = self._get_auth_params(server)
                
                # Try -L first
                result = subprocess.run(
                    ['smbclient', '-L', server, '-I', server] + auth_params,
                    capture_output=True,
                    text=True,
                    timeout=10
                )
                
                print(f"DEBUG: smbclient -L {server} returned exit code {result.returncode}")
                print(f"DEBUG: stdout: {result.stdout[:500]}")
                print(f"DEBUG: stderr: {result.stderr[:500]}")
                
                if result.returncode == 0:
                    shares = self._parse_shares(result.stdout, server)
                    print(f"DEBUG: Parsed {len(shares)} shares")
                elif not has_creds:
                    # Try guest
                    result = subprocess.run(
                        ['smbclient', '-L', server, '-I', server, '-U', 'guest%'],
                        capture_output=True,
                        text=True,
                        timeout=10
                    )
                    if result.returncode == 0:
                        shares = self._parse_shares(result.stdout, server)
                        print(f"DEBUG: Guest access - parsed {len(shares)} shares")
                    else:
                        # Needs authentication
                        needs_auth = True
                        print(f"DEBUG: Authentication needed for {server}")
                else:
                    # Had credentials but failed
                    print(f"DEBUG: Authentication failed with stored credentials")
                    needs_auth = True
            
            except Exception as e:
                print(f"Error loading shares for {server}: {e}")
            finally:
                if cred_file:
                    self._cleanup_cred_file(cred_file)
            
            if needs_auth:
                GLib.idle_add(self._prompt_and_retry_shares, server)
            else:
                GLib.idle_add(self._display_shares, server, shares)
        
        thread = threading.Thread(target=load_thread)
        thread.daemon = True
        thread.start()
    
    def _prompt_and_retry_shares(self, server):
        """Prompt for credentials and retry loading shares"""
        username, password = self._prompt_for_credentials(server, False)
        
        if username is not None:
            # Store credentials
            self.server_credentials[server] = {
                'username': username,
                'password': password
            }
            # Retry loading
            self._load_shares_for_server(server)
        else:
            self.status_label.set_markup(f"<span foreground='orange'>Authentication cancelled for {server}</span>")
            # Go back to servers view
            self.on_back_to_servers(None)
        
        return False
    
    def _display_shares(self, server, shares):
        """Display shares in the list view"""
        self.store.clear()
        if shares:
            for share_name, share_path in shares:
                self.store.append([share_name, share_path, "folder-remote", "share"])
            self.status_label.set_markup(f"<span foreground='green'>Found {len(shares)} share(s) on {server}. Double-click to select.</span>")
        else:
            self.status_label.set_markup(f"<span foreground='orange'>No shares found on {server}</span>")
        return False
    
    def _load_item_children(self, treeiter):
        """Load children (folders) for a share or folder"""
        model = self.treeview.get_model()
        path = model[treeiter][1]
        item_type = model[treeiter][2]
        
        # Get server from path
        server = self._get_server_from_path(path)
        if not server:
            return
        
        # Mark as loading
        self.status_label.set_markup(f"<i>Loading contents of {path}...</i>")
        
        def load_thread():
            folders = []
            cred_file = None
            
            # Parse the path to get server and share
            if path.startswith('//'):
                parts = path[2:].split('/', 1)
                if len(parts) >= 2:
                    server = parts[0]
                    share_and_subdir = parts[1]
                    share_parts = share_and_subdir.split('/', 1)
                    share = share_parts[0]
                    subdir = share_parts[1] if len(share_parts) > 1 else ""
                    
                    # Build smbclient command
                    smb_path = f"//{server}/{share}"
                    auth_params, has_creds, cred_file = self._get_auth_params(server)
                    cmd = ['smbclient', smb_path] + auth_params + ['-c', f'cd "{subdir}"; ls']
                    
                    try:
                        result = subprocess.run(
                            cmd,
                            capture_output=True,
                            text=True,
                            timeout=10
                        )
                        
                        if result.returncode != 0 and not has_creds:
                            # Try with guest if anonymous failed and no credentials provided
                            cmd = ['smbclient', smb_path, '-U', 'guest%', '-c', f'cd "{subdir}"; ls']
                            result = subprocess.run(
                                cmd,
                                capture_output=True,
                                text=True,
                                timeout=10
                            )
                        
                        if result.returncode == 0:
                            folders = self._parse_smbclient_ls(result.stdout, path)
                        elif result.returncode != 0:
                            # Access denied - need credentials
                            if cred_file:
                                self._cleanup_cred_file(cred_file)
                            GLib.idle_add(self._handle_auth_failure, treeiter, server, 'folder')
                            return
                    except:
                        pass
                    finally:
                        if cred_file:
                            self._cleanup_cred_file(cred_file)
            
            GLib.idle_add(self._load_children_complete, treeiter, folders)
        
        thread = threading.Thread(target=load_thread)
        thread.daemon = True
        thread.start()
    
    def _load_children_complete(self, treeiter, folders):
        """Called when folder loading completes"""
        model = self.treeview.get_model()
        
        # Remove any existing placeholder children
        child = model.iter_children(treeiter)
        while child:
            model.remove(child)
            child = model.iter_children(treeiter)
        
        # Mark as loaded
        model[treeiter][4] = True
        
        if folders:
            for folder_name, folder_path in folders:
                # Add folder with a dummy child so it shows as expandable
                folder_iter = model.append(treeiter, [folder_name, folder_path, "Folder", "folder", False])
                # Add dummy child
                model.append(folder_iter, ["Loading...", "", "Loading", "emblem-synchronizing", False])
            self.status_label.set_markup(f"<span foreground='green'>Found {len(folders)} folder(s)</span>")
        else:
            # Only show error if there really were no folders (not just hidden/filtered)
            self.status_label.set_markup("<span foreground='blue'>No subfolders found (share may be empty)</span>")
        
        return False
    
    def _parse_smbclient_ls(self, output, base_path):
        """Parse smbclient ls output to extract folders"""
        folders = []
        
        for line in output.split('\n'):
            line = line.strip()
            
            # Look for directory entries (marked with D)
            if 'D' in line and not line.startswith('blocks'):
                parts = line.split()
                
                # Find the filename (it's before the attributes)
                # Format is typically: "  dirname    D    size  date time"
                if len(parts) >= 2:
                    # The directory name is the first part
                    dirname = parts[0]
                    
                    # Skip . and .. and special folders
                    if dirname in ['.', '..'] or dirname.startswith('$'):
                        continue
                    
                    # Build full path
                    if base_path.endswith('/'):
                        full_path = f"{base_path}{dirname}"
                    else:
                        full_path = f"{base_path}/{dirname}"
                    
                    folders.append((dirname, full_path))
        
        return folders
    
    def _load_shares(self, server_iter, server, keep_expanded=False):
        """Load shares for a server"""
        model = self.treeview.get_model()
        
        # Only remove children if there are actual shares/errors, not when retrying with auth
        if not keep_expanded:
            # Remove existing children
            child = model.iter_children(server_iter)
            while child:
                model.remove(child)
                child = model.iter_children(server_iter)
        
        self.status_label.set_markup(f"<i>Loading shares from {server}...</i>")
        
        def load_thread():
            shares = []
            error_msg = None
            needs_auth = False
            cred_file = None
            
            try:
                # Get authentication parameters
                auth_params, has_creds, cred_file = self._get_auth_params(server)
                
                # Try -L first with proper NetBIOS options
                result = subprocess.run(
                    ['smbclient', '-L', server, '-I', server] + auth_params,
                    capture_output=True,
                    text=True,
                    timeout=10
                )
                
                if result.returncode != 0 and not has_creds:
                    # Try with guest if anonymous failed and no credentials provided
                    result = subprocess.run(
                        ['smbclient', '-L', server, '-I', server, '-U', 'guest%'],
                        capture_output=True,
                        text=True,
                        timeout=10
                    )
                
                # If -L fails with NOT_FOUND, try alternative discovery using IPC$
                if result.returncode != 0 and 'NT_STATUS_NOT_FOUND' in (result.stderr + result.stdout):
                    # Try accessing IPC$ share to verify connection
                    result = subprocess.run(
                        ['smbclient', f'//{server}/IPC$'] + auth_params + ['-c', 'ls'],
                        capture_output=True,
                        text=True,
                        timeout=10
                    )
                    
                    if result.returncode == 0:
                        # Connection works but can't list shares
                        # Show error that user needs to manually enter share name
                        error_msg = f"Cannot auto-discover shares on {server}. Please enter share name manually in the path field."
                        shares = []
                    else:
                        needs_auth = True
                        error_msg = f"Cannot connect to {server}. Try using IP address or verify server name."
                elif result.returncode == 0:
                    shares = self._parse_shares(result.stdout, server)
                else:
                    needs_auth = True
                    # Check if we had credentials but they failed
                    if has_creds:
                        # Show actual error from smbclient
                        stderr_output = result.stderr.strip()
                        stdout_output = result.stdout.strip()
                        combined = stderr_output + stdout_output
                        
                        if 'NT_STATUS_LOGON_FAILURE' in combined:
                            error_msg = "Authentication failed - invalid username or password"
                        elif 'NT_STATUS_ACCESS_DENIED' in combined:
                            error_msg = "Access denied"
                        elif 'NT_STATUS_NOT_FOUND' in combined:
                            error_msg = f"Server {server} not found. Try using IP address instead."
                        elif combined:
                            # Show first line of actual error
                            error_line = combined.split('\n')[0][:100]
                            error_msg = f"Error: {error_line}"
                        else:
                            error_msg = f"Failed with exit code {result.returncode}"
                    else:
                        if 'NT_STATUS_NOT_FOUND' in (result.stderr + result.stdout):
                            error_msg = f"Server {server} not found. Try using IP address instead."
                        else:
                            error_msg = "Access denied"
            
            except FileNotFoundError:
                error_msg = "smbclient not installed"
            except subprocess.TimeoutExpired:
                error_msg = "Connection timeout"
            except Exception as e:
                error_msg = f"Exception: {str(e)}"
            finally:
                # Clean up credentials file
                if cred_file:
                    self._cleanup_cred_file(cred_file)
            
            # Add debug info for error cases
            if error_msg and has_creds:
                # For debugging - show what we tried
                debug_info = f"DEBUG: Tried connecting to '{server}' with credentials"
                if result:
                    debug_info += f" (exit code: {result.returncode})"
                    if result.stderr:
                        debug_info += f"\nSTDERR: {result.stderr[:200]}"
                    if result.stdout:
                        debug_info += f"\nSTDOUT: {result.stdout[:200]}"
                print(debug_info)  # Log to terminal
            
            # Only prompt for auth if we don't have credentials yet, or if there's a non-auth error
            if needs_auth and not has_creds and not (error_msg and error_msg.startswith("smbclient")):
                GLib.idle_add(self._handle_auth_failure, server_iter, server, 'server')
            else:
                GLib.idle_add(self._load_shares_complete, server_iter, server, shares, error_msg)
        
        thread = threading.Thread(target=load_thread)
        thread.daemon = True
        thread.start()
    
    def _handle_auth_failure(self, treeiter, server, item_type):
        """Handle authentication failure by prompting for credentials"""
        retry = server in self.server_credentials
        username, password = self._prompt_for_credentials(server, retry)
        
        if username is not None:
            # Store credentials
            self.server_credentials[server] = {
                'username': username,
                'password': password
            }
            
            # Retry the operation keeping expansion state
            if item_type == 'server':
                # Mark that we should expand after loading
                self.pending_expand_path = True  # Use True as a flag, not actual path
                self._load_shares(treeiter, server, keep_expanded=True)
            else:
                self._load_item_children(treeiter)
        else:
            # User cancelled
            model = self.treeview.get_model()
            if item_type == 'server':
                model.append(treeiter, ["(Authentication cancelled)", "", "Error", "dialog-error", True])
            self.status_label.set_markup("<span foreground='orange'>Authentication cancelled</span>")
        
        return False
    
    def _load_shares_complete(self, server_iter, server, shares, error_msg):
        """Called when share loading completes"""
        model = self.treeview.get_model()
        
        # Always remove existing children first to avoid duplicates
        child = model.iter_children(server_iter)
        while child:
            model.remove(child)
            child = model.iter_children(server_iter)
        
        if error_msg:
            if "not found" in error_msg.lower() or "cannot connect" in error_msg.lower():
                # Add helpful message about using IP or manual entry
                model.append(server_iter, [f"({error_msg})", "", "Error", "dialog-warning", True])
                model.append(server_iter, ["Tip: Use IP address or type path manually", "", "Info", "dialog-information", True])
                self.status_label.set_markup(f"<span foreground='orange'>{error_msg}</span>")
            elif "Cannot auto-discover" in error_msg:
                # Server reachable but can't list shares
                model.append(server_iter, ["(Cannot list shares automatically)", "", "Info", "dialog-information", True])
                model.append(server_iter, ["Type share path manually: //server/sharename", "", "Info", "dialog-information", True])
                self.status_label.set_markup(f"<span foreground='orange'>Server reachable but cannot auto-discover shares. Enter path manually.</span>")
            else:
                model.append(server_iter, [f"({error_msg})", "", "Error", "dialog-error", True])
                self.status_label.set_markup(f"<span foreground='red'>Error loading {server}: {error_msg}</span>")
        elif shares:
            for share_name, share_path in shares:
                # Add share with a dummy child so it shows as expandable
                share_iter = model.append(server_iter, [share_name, share_path, "Share", "folder-remote", False])
                # Add dummy child
                model.append(share_iter, ["Loading...", "", "Loading", "emblem-synchronizing", False])
            
            # Expand the server to show shares immediately (already in idle callback)
            server_path = model.get_path(server_iter)
            self.treeview.expand_row(server_path, False)
            
            # Clear the pending flag
            if self.pending_expand_path is not None:
                self.pending_expand_path = None
            
            self.status_label.set_markup(f"<span foreground='green'>Found {len(shares)} share(s) on {server}. Expand shares to browse folders.</span>")
        else:
            model.append(server_iter, ["(No shares found)", "", "Info", "dialog-information", True])
            self.status_label.set_markup(f"<span foreground='orange'>No accessible shares on {server}</span>")
        
        return False
    
    def _parse_shares(self, output, server):
        """Parse smbclient output to extract shares"""
        shares = []
        in_shares = False
        
        for line in output.split('\n'):
            line = line.strip()
            
            if 'Sharename' in line:
                in_shares = True
                continue
            
            if in_shares:
                if not line or line.startswith('---') or line.startswith('SMB'):
                    continue
                
                if 'Server' in line or 'Workgroup' in line:
                    break
                
                parts = line.split()
                if len(parts) >= 2:
                    share_name = parts[0]
                    share_type = parts[1]
                    
                    if share_type == 'Disk' and not share_name.endswith('$'):
                        share_path = f"//{server}/{share_name}"
                        shares.append((share_name, share_path))
        
        return shares
    
    def get_selected_path(self):
        """Get the selected path from the entry"""
        path = self.path_entry.get_text().strip()
        
        # Also check if something is selected in the tree
        if not path:
            selection = self.treeview.get_selection()
            model, treeiter = selection.get_selected()
            if treeiter:
                item_type = model[treeiter][2]
                if item_type == "Share":
                    path = model[treeiter][1]
        
        return path if path else None
    
    def get_selected_credentials(self):
        """Get credentials for the selected server"""
        if self.selected_server and self.selected_server in self.server_credentials:
            return self.server_credentials[self.selected_server]
        return None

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
        # Get shared credentials and servers from parent window if available
        parent_window = self.get_transient_for()
        shared_creds = None
        shared_servers = None
        if hasattr(parent_window, 'network_credentials'):
            shared_creds = parent_window.network_credentials
        if hasattr(parent_window, 'discovered_servers'):
            shared_servers = parent_window.discovered_servers
        
        dialog = NetworkBrowserDialog(self, shared_creds, shared_servers)
        response = dialog.run()
        if response == Gtk.ResponseType.OK:
            path = dialog.get_selected_path()
            if path:
                self.device_entry.set_text(path)
                
                # Auto-populate credentials if available
                creds = dialog.get_selected_credentials()
                if creds:
                    username = creds.get('username', '')
                    password = creds.get('password', '')
                    if username:
                        self.username_entry.set_text(username)
                    if password:
                        self.password_entry.set_text(password)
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
            # Extract UUID if device uses UUID= format
            device_to_match = self.entry.device
            if device_to_match.startswith('UUID='):
                # Try to resolve UUID to device path
                uuid = device_to_match[5:]
                uuid_path = f"/dev/disk/by-uuid/{uuid}"
                try:
                    if os.path.exists(uuid_path):
                        resolved_device = os.path.realpath(uuid_path)
                        # Try to match resolved device
                        for i, row in enumerate(self.device_store):
                            if row[1] == resolved_device:
                                self.device_combo.set_active(i)
                                break
                except:
                    pass
            else:
                # Direct device path match
                for i, row in enumerate(self.device_store):
                    if row[1] == device_to_match:
                        self.device_combo.set_active(i)
                        break
            
            # If still not matched, populate manual entry
            if self.device_combo.get_active() < 0:
                self.device_entry.set_text(self.entry.device)
        
        device_box.pack_start(self.device_combo, True, True, 0)
        
        # Manual entry option
        self.device_entry = Gtk.Entry()
        self.device_entry.set_placeholder_text("or enter device/UUID manually")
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
        
        # Defaults option - separate and special
        self.defaults_check = Gtk.CheckButton(label="defaults (use system defaults - disables custom options below)")
        # Set defaults checked by default for new mounts
        self.defaults_check.set_active(not entry)
        self.defaults_check.set_tooltip_text("Use default mount options: rw, suid, dev, exec, auto, nouser, async. When enabled, all options below are ignored.")
        self.defaults_check.connect("toggled", self._on_defaults_toggled)
        options_box.pack_start(self.defaults_check, False, False, 0)
        
        # Mount without password option
        self.passwordless_check = Gtk.CheckButton(label="mount without password (user, noauto)")
        # Set passwordless checked by default for new mounts
        self.passwordless_check.set_active(not entry)
        self.passwordless_check.set_tooltip_text("Enable passwordless mounting: sets 'user' (allows non-root mounting) and 'noauto' (prevents boot-time mount). These flags work with or without defaults.")
        self.passwordless_check.connect("toggled", self._on_passwordless_toggled)
        options_box.pack_start(self.passwordless_check, False, False, 0)
        
        options_box.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 3)
        
        # Store user preferences
        self.user_prefs = {
            'user': True, 'noauto': True, 'rw': True, 'exec': True, 
            'nosuid': True, 'nodev': True, 'nofail': True, 
            'xgvfsshow': True, 'async': True
        }
        
        # Create grid for options in 3 rows
        options_grid = Gtk.Grid()
        options_grid.set_column_spacing(15)
        options_grid.set_row_spacing(6)
        options_grid.set_column_homogeneous(True)
        
        # Row 1: Essential options
        self.user_check = Gtk.CheckButton(label="user")
        self.user_check.set_tooltip_text("Allow regular users to mount/unmount without sudo")
        options_grid.attach(self.user_check, 0, 0, 1, 1)
        
        self.noauto_check = Gtk.CheckButton(label="noauto")
        self.noauto_check.set_tooltip_text("Do not mount at boot (prevents password prompts)")
        options_grid.attach(self.noauto_check, 1, 0, 1, 1)
        
        self.nofail_check = Gtk.CheckButton(label="nofail")
        self.nofail_check.set_tooltip_text("Boot continues even if mount fails")
        options_grid.attach(self.nofail_check, 2, 0, 1, 1)
        
        self.xgvfsshow_check = Gtk.CheckButton(label="x-gvfs-show")
        self.xgvfsshow_check.set_tooltip_text("Show in file managers")
        options_grid.attach(self.xgvfsshow_check, 3, 0, 1, 1)
        
        # Row 2: Read/Write & Execution
        self.rw_check = Gtk.CheckButton(label="rw")
        self.rw_check.set_tooltip_text("Read-write access")
        self.rw_check.connect("toggled", self._on_rw_toggled)
        options_grid.attach(self.rw_check, 0, 1, 1, 1)
        
        self.ro_check = Gtk.CheckButton(label="ro")
        self.ro_check.set_tooltip_text("Read-only access")
        self.ro_check.connect("toggled", self._on_ro_toggled)
        options_grid.attach(self.ro_check, 1, 1, 1, 1)
        
        self.exec_check = Gtk.CheckButton(label="exec")
        self.exec_check.set_tooltip_text("Allow binary execution")
        self.exec_check.connect("toggled", self._on_exec_toggled)
        options_grid.attach(self.exec_check, 2, 1, 1, 1)
        
        self.noexec_check = Gtk.CheckButton(label="noexec")
        self.noexec_check.set_tooltip_text("Block binary execution")
        self.noexec_check.connect("toggled", self._on_noexec_toggled)
        options_grid.attach(self.noexec_check, 3, 1, 1, 1)
        
        # Row 3: Security & Performance
        self.nosuid_check = Gtk.CheckButton(label="nosuid")
        self.nosuid_check.set_tooltip_text("Block setuid/setgid (security)")
        self.nosuid_check.connect("toggled", self._on_nosuid_toggled)
        options_grid.attach(self.nosuid_check, 0, 2, 1, 1)
        
        self.suid_check = Gtk.CheckButton(label="suid")
        self.suid_check.set_tooltip_text("Allow setuid/setgid")
        self.suid_check.connect("toggled", self._on_suid_toggled)
        options_grid.attach(self.suid_check, 1, 2, 1, 1)
        
        self.nodev_check = Gtk.CheckButton(label="nodev")
        self.nodev_check.set_tooltip_text("Block device files (security)")
        self.nodev_check.connect("toggled", self._on_nodev_toggled)
        options_grid.attach(self.nodev_check, 2, 2, 1, 1)
        
        self.dev_check = Gtk.CheckButton(label="dev")
        self.dev_check.set_tooltip_text("Allow device files")
        self.dev_check.connect("toggled", self._on_dev_toggled)
        options_grid.attach(self.dev_check, 3, 2, 1, 1)
        
        # Row 4: I/O sync
        self.async_check = Gtk.CheckButton(label="async")
        self.async_check.set_tooltip_text("Asynchronous I/O (faster)")
        self.async_check.connect("toggled", self._on_async_toggled)
        options_grid.attach(self.async_check, 0, 3, 1, 1)
        
        self.sync_check = Gtk.CheckButton(label="sync")
        self.sync_check.set_tooltip_text("Synchronous I/O (safer for USB)")
        self.sync_check.connect("toggled", self._on_sync_toggled)
        options_grid.attach(self.sync_check, 1, 3, 1, 1)
        
        options_box.pack_start(options_grid, False, False, 0)
        
        info_label = Gtk.Label(label="<i>Recommended: user, noauto, rw, nosuid, nodev, nofail, x-gvfs-show, async</i>", xalign=0)
        info_label.set_use_markup(True)
        info_label.set_line_wrap(True)
        options_box.pack_start(info_label, False, False, 5)
        
        # Additional options
        label = Gtk.Label(label="Additional Options:", xalign=0)
        options_box.pack_start(label, False, False, 0)
        
        self.options_entry = Gtk.Entry()
        self.options_entry.set_placeholder_text("e.g., uid=1000,gid=1000,umask=022")
        if self.entry.options:
            # Parse existing options
            self._parse_mount_options(self.entry.options)
        else:
            # Set recommended defaults for new entries
            self._apply_recommended_defaults()
        
        options_box.pack_start(self.options_entry, False, False, 0)
        
        options_frame.add(options_box)
        grid.attach(options_frame, 0, 4, 2, 1)
        
        box.pack_start(grid, True, True, 0)
        self.show_all()
    
    def _on_defaults_toggled(self, button):
        """Handle defaults checkbox - enable/disable other options"""
        is_defaults = button.get_active()
        
        # Get list of option checkboxes
        option_checks = [
            self.user_check, self.noauto_check, self.rw_check, self.ro_check,
            self.exec_check, self.noexec_check, self.suid_check, self.nosuid_check,
            self.dev_check, self.nodev_check, self.nofail_check, self.xgvfsshow_check,
            self.async_check, self.sync_check
        ]
        
        if is_defaults:
            # Save current states to user preferences
            self.user_prefs['user'] = self.user_check.get_active()
            self.user_prefs['noauto'] = self.noauto_check.get_active()
            self.user_prefs['rw'] = self.rw_check.get_active()
            self.user_prefs['exec'] = self.exec_check.get_active()
            self.user_prefs['nosuid'] = self.nosuid_check.get_active()
            self.user_prefs['nodev'] = self.nodev_check.get_active()
            self.user_prefs['nofail'] = self.nofail_check.get_active()
            self.user_prefs['xgvfsshow'] = self.xgvfsshow_check.get_active()
            self.user_prefs['async'] = self.async_check.get_active()
            
            # Disable all checkboxes
            for check in option_checks:
                check.set_sensitive(False)
        else:
            # Enable all checkboxes
            for check in option_checks:
                check.set_sensitive(True)
            
            # Re-apply passwordless state if active
            if self.passwordless_check.get_active():
                self.user_check.set_sensitive(False)
                self.noauto_check.set_sensitive(False)
            
            # Restore user preferences
            self.user_check.set_active(self.user_prefs.get('user', True))
            self.noauto_check.set_active(self.user_prefs.get('noauto', True))
            self.rw_check.set_active(self.user_prefs.get('rw', True))
            self.ro_check.set_active(not self.user_prefs.get('rw', True))
            self.exec_check.set_active(self.user_prefs.get('exec', True))
            self.noexec_check.set_active(not self.user_prefs.get('exec', True))
            self.nosuid_check.set_active(self.user_prefs.get('nosuid', True))
            self.suid_check.set_active(not self.user_prefs.get('nosuid', True))
            self.nodev_check.set_active(self.user_prefs.get('nodev', True))
            self.dev_check.set_active(not self.user_prefs.get('nodev', True))
            self.nofail_check.set_active(self.user_prefs.get('nofail', True))
            self.xgvfsshow_check.set_active(self.user_prefs.get('xgvfsshow', True))
            self.async_check.set_active(self.user_prefs.get('async', True))
            self.sync_check.set_active(not self.user_prefs.get('async', True))
    
    def _on_passwordless_toggled(self, button):
        """Handle passwordless mount checkbox - ensure user and noauto are set"""
        is_passwordless = button.get_active()
        
        if is_passwordless:
            # Enable user and noauto
            self.user_check.set_active(True)
            self.noauto_check.set_active(True)
            # Disable these checkboxes so user can't change them
            self.user_check.set_sensitive(False)
            self.noauto_check.set_sensitive(False)
        else:
            # Uncheck user and noauto
            self.user_check.set_active(False)
            self.noauto_check.set_active(False)
            # Re-enable user and noauto checkboxes (unless defaults is active)
            if not self.defaults_check.get_active():
                self.user_check.set_sensitive(True)
                self.noauto_check.set_sensitive(True)
    
    def _apply_recommended_defaults(self):
        """Apply recommended default settings"""
        self.user_check.set_active(True)
        self.noauto_check.set_active(True)
        self.rw_check.set_active(True)
        self.ro_check.set_active(False)
        self.exec_check.set_active(True)
        self.noexec_check.set_active(False)
        self.nosuid_check.set_active(True)
        self.suid_check.set_active(False)
        self.nodev_check.set_active(True)
        self.dev_check.set_active(False)
        self.nofail_check.set_active(True)
        self.xgvfsshow_check.set_active(True)
        self.async_check.set_active(True)
        self.sync_check.set_active(False)
    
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
        
        # Passwordless mount ensures user and noauto are always included
        if self.passwordless_check.get_active() or self.user_check.get_active():
            options.append("user")
        
        if self.passwordless_check.get_active() or self.noauto_check.get_active():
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
        self.set_border_width(0)
        
        # Shared credentials storage for network browsing
        self.network_credentials = {}  # Persists across dialog instances
        self.discovered_servers = []  # Persists across dialog instances
        
        # Check for root privileges
        if os.geteuid() != 0:
            self.show_warning_not_root()
        
        # Main container
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.add(vbox)
        
        # Create combined view with local partitions on top, network shares below
        # Local partitions section
        local_page = self.create_local_page()
        vbox.pack_start(local_page, True, True, 0)
        
        # Separator between sections
        separator = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        vbox.pack_start(separator, False, False, 0)
        
        # Network shares section
        samba_page = self.create_samba_page()
        vbox.pack_start(samba_page, True, True, 10)
        
        # Status bar container
        statusbar_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        statusbar_box.set_margin_start(5)
        statusbar_box.set_margin_end(5)
        statusbar_box.set_margin_top(2)
        statusbar_box.set_margin_bottom(2)
        
        # Add background color matching list view
        css_provider = Gtk.CssProvider()
        css_provider.load_from_data(b"""
            #statusbar_box {
                background-color: @theme_base_color;
                border-top: 1px solid @borders;
            }
        """)
        statusbar_context = statusbar_box.get_style_context()
        statusbar_context.add_provider(css_provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        statusbar_box.set_name("statusbar_box")
        
        # Status label
        status_label = Gtk.Label(label="Status:")
        status_label.set_xalign(0)
        statusbar_box.pack_start(status_label, False, False, 0)
        
        # Status bar
        self.statusbar = Gtk.Statusbar()
        statusbar_box.pack_start(self.statusbar, True, True, 0)
        
        vbox.pack_start(statusbar_box, False, False, 0)
        
        # Load initial data
        self.load_samba_mounts()
        self.load_local_mounts()
        
        self.show_all()
    
    def create_samba_page(self):
        """Create the Samba mounts management page"""
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        
        # Section header
        header_label = Gtk.Label()
        header_label.set_markup("<b>Network Shares (Samba/CIFS)</b>")
        header_label.set_xalign(0)
        vbox.pack_start(header_label, False, False, 0)
        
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
        scrolled.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.ALWAYS)
        scrolled.set_overlay_scrolling(False)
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
        
        # Section header
        header_label = Gtk.Label()
        header_label.set_markup("<b>Local Partitions</b>")
        header_label.set_xalign(0)
        vbox.pack_start(header_label, False, False, 0)
        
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
        
        # List view with scrolling
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.ALWAYS)
        scrolled.set_overlay_scrolling(False)
        scrolled.set_vexpand(True)
        vbox.pack_start(scrolled, True, True, 0)
        
        # Create list store: device_name, uuid, mountpoint, fstype, options, entry_object
        self.local_liststore = Gtk.ListStore(str, str, str, str, str, object)
        
        self.local_treeview = Gtk.TreeView(model=self.local_liststore)
        
        # Device Name column
        renderer = Gtk.CellRendererText()
        column = Gtk.TreeViewColumn("Device", renderer, text=0)
        column.set_resizable(True)
        column.set_min_width(80)
        column.set_max_width(120)
        self.local_treeview.append_column(column)
        
        # UUID column
        renderer = Gtk.CellRendererText()
        renderer.set_property("ellipsize", Pango.EllipsizeMode.END)
        column = Gtk.TreeViewColumn("UUID", renderer, text=1)
        column.set_resizable(True)
        column.set_min_width(250)
        self.local_treeview.append_column(column)
        
        # Mount point column
        renderer = Gtk.CellRendererText()
        column = Gtk.TreeViewColumn("Mount Point", renderer, text=2)
        column.set_resizable(True)
        column.set_min_width(150)
        self.local_treeview.append_column(column)
        
        # Filesystem type column
        renderer = Gtk.CellRendererText()
        column = Gtk.TreeViewColumn("Type", renderer, text=3)
        column.set_resizable(True)
        column.set_min_width(80)
        self.local_treeview.append_column(column)
        
        # Options column
        renderer = Gtk.CellRendererText()
        renderer.set_property("ellipsize", Pango.EllipsizeMode.END)
        column = Gtk.TreeViewColumn("Options", renderer, text=4)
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
        except Exception as e:
            self.show_error(f"Error loading Samba mounts: {str(e)}")
    
    def load_local_mounts(self):
        """Load local partition mounts from fstab"""
        self.local_liststore.clear()
        try:
            entries = FstabManager.get_local_entries()
            for entry in entries:
                device_name, uuid = self._parse_device_info(entry.device)
                self.local_liststore.append([
                    device_name,
                    uuid,
                    entry.mountpoint,
                    entry.fstype,
                    entry.options,
                    entry
                ])
        except Exception as e:
            self.show_error(f"Error loading local mounts: {str(e)}")
    
    def _parse_device_info(self, device):
        """Extract device name and UUID from device string"""
        # If device is a UUID=... format, extract the UUID and try to resolve device name
        if device.startswith('UUID='):
            uuid = device[5:]  # Remove 'UUID=' prefix
            # Try to find the actual device name from /dev/disk/by-uuid/
            import glob
            uuid_path = f"/dev/disk/by-uuid/{uuid}"
            try:
                if os.path.exists(uuid_path):
                    device_name = os.path.basename(os.path.realpath(uuid_path))
                else:
                    device_name = "(unknown)"
            except:
                device_name = "(unknown)"
            return device_name, uuid
        else:
            # Regular device path like /dev/sda1
            device_name = os.path.basename(device) if '/' in device else device
            # Try to find UUID for this device
            try:
                result = subprocess.run(
                    ['blkid', '-s', 'UUID', '-o', 'value', device],
                    capture_output=True,
                    text=True,
                    timeout=2
                )
                uuid = result.stdout.strip() if result.returncode == 0 else ""
            except:
                uuid = ""
            return device_name, uuid
    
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
        
        entry = model[treeiter][5]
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
        
        entry = model[treeiter][5]
        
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
        
        entry = model[treeiter][5]
        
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
