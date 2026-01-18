# Mount Manager - Network & Local Partitions

A GTK-based GUI application for managing both Samba/CIFS network folder automounts and local partition automounts on Linux. This tool provides a visual interface to add, edit, and delete mounts in `/etc/fstab`, making it easy to configure both network folders and local partitions that can be mounted without entering your password.

## Features

### Network Shares (Samba/CIFS)
- 📋 **Visual Mount Management**: View all Samba mounts in a clear list
- ➕ **Easy Adding**: Add new network mounts with a simple form interface
- ✏️ **Edit Existing**: Modify mount configurations visually
- 🗑️ **Delete Mounts**: Remove mounts with confirmation
- 🧪 **Test Mounts**: Test if a mount works before rebooting

### Local Partitions
- 💿 **Partition Detection**: Automatically detects available local partitions
- 🔓 **Password-less Mounting**: Configure partitions to mount without sudo/password
- 🎛️ **Flexible Options**: Support for ext4, ext3, ntfs, vfat, exfat, xfs, btrfs, and more
- 🆔 **UUID Support**: Use UUIDs instead of device paths for stable mounting
- 👤 **User Mounting**: Enable regular users to mount/unmount partitions

### General
- 💾 **Automatic Backups**: Creates timestamped backups of fstab before any changes
- 🔒 **Safe Editing**: Validates entries before writing to fstab
- 🔄 **Hot Apply**: Apply changes without rebooting

## Requirements

- Linux operating system
- Python 3.6 or higher
- GTK 3
- PyGObject (Python GTK bindings)
- Root/sudo privileges (for editing /etc/fstab)

## Installation

### Install Dependencies

**On Fedora/RHEL/Nobara:**
```bash
sudo dnf install python3-gobject gtk3 cifs-utils
```

**On Debian/Ubuntu:**
```bash
sudo apt update
sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-3.0 cifs-utils
```

**On Arch Linux:**
```bash
sudo pacman -S python-gobject gtk3 cifs-utils
```

### Clone or Download

```bash
cd /path/to/desired/location
# Download the files to this directory
```

### Make Executable

```bash
chmod +x samba_mount_manager.py
```

## Usage

### Running the Application

The application requires root privileges to edit `/etc/fstab`:

```bash
sudo python3 samba_mount_manager.py
```

Or if you made it executable:

```bash
sudo ./samba_mount_manager.py
```

## Usage

### Running the Application

The application requires root privileges to edit `/etc/fstab`:

```bash
sudo python3 samba_mount_manager.py
```

Or if you made it executable:

```bash
sudo ./samba_mount_manager.py
```

The application has two tabs:
- **Network Shares (Samba/CIFS)**: Manage network folder mounts
- **Local Partitions**: Manage local disk partition mounts

### Adding a Network Share Mount

1. Go to the **Network Shares (Samba/CIFS)** tab
2. Click the **Add** button (➕) in the toolbar
3. Fill in the mount details:
   - **Server/Share**: The network path (e.g., `//192.168.1.100/shared` or `//server.local/documents`)
   - **Mount Point**: Local directory where the share will be mounted (e.g., `/mnt/network_folder`)
   - **Username**: Your username for the share
   - **Password**: Your password (optional - can use credentials file instead)
   - **Domain**: Windows domain if applicable
4. Configure advanced options if needed:
   - Auto-mount at boot (checked by default)
   - Allow regular users to mount
   - Additional mount options
5. Click **OK** to save

The mount point directory will be created automatically if it doesn't exist.

### Adding a Local Partition Mount (Password-less Access)

1. Go to the **Local Partitions** tab
2. Click the **Add** button (➕) in the toolbar
3. Configure the mount:
   - **Device**: Select from detected partitions or enter manually (e.g., `/dev/sdb1`)
   - **Use UUID**: Recommended for stable mounting across reboots
   - **Filesystem Type**: Select the partition's filesystem (ext4, ntfs, vfat, etc.)
   - **Mount Point**: Where to mount the partition (e.g., `/mnt/data`)
4. Configure options for password-less access:
   - ✅ **Allow regular users to mount (user)**: Enables mounting without sudo
   - ✅ **Do not auto-mount at boot (noauto)**: Prevents boot-time mount attempts that require password
   - **Additional Options**: Add options like `nofail`, `x-gvfs-show` for better integration
5. Click **OK** to save

**Key Settings for Password-less Mounting:**
- Enable **"user"** option - allows non-root users to mount
- Enable **"noauto"** option - prevents automatic mounting at boot (which would require password)
- Use **UUID** - more reliable than device paths which can change

After configuration, you can mount the partition by clicking on it in your file manager or using:
```bash
mount /mnt/your_mountpoint
```

No sudo or password required!

### Editing a Mount

1. Select a mount from the list in either tab
2. Click the **Edit** button (✏️)
3. Modify the settings
4. Click **OK** to save

### Deleting a Mount

1. Select a mount from the list in either tab
2. Click the **Delete** button (🗑️)
3. Confirm the deletion

### Testing a Mount

1. Select a mount from the list in either tab
2. Click the **Test** button (▶️)
3. The application will attempt to mount it
4. A success or error message will be displayed

### Refreshing the List

Click the **Refresh** button (🔄) to reload mounts from `/etc/fstab` in the current tab.

### Applying Changes

Click the **Apply** button to run `mount -a`, which mounts all configured entries without rebooting.

## Mount Configuration Details

### Network Share Options

- **username**: Login username for the share
- **password**: Login password (stored in plain text - see security notes below)
- **domain**: Windows domain name
- **uid/gid**: User and group ID for file ownership (automatically set to current user)

**Advanced Options:**
- **noauto**: Don't mount automatically at boot (unchecked by default)
- **user**: Allow non-root users to mount/unmount
- **file_mode**: Permission mode for files (e.g., `0755`)
- **dir_mode**: Permission mode for directories (e.g., `0755`)
- **vers**: SMB protocol version (e.g., `3.0`)

### Local Partition Options

- **user**: Allow non-root users to mount/unmount (recommended for password-less access)
- **noauto**: Don't mount at boot - prevents password prompts (recommended)
- **defaults**: Standard options (rw, suid, dev, exec, auto, nouser, async)
- **nofail**: Don't report errors if device doesn't exist at boot
- **x-gvfs-show**: Make the mount visible in file managers
- **uid/gid**: Set ownership for filesystems that don't support permissions (vfat, ntfs)

**Common Filesystem-Specific Options:**

**For NTFS partitions:**
```
uid=1000,gid=1000,dmask=022,fmask=133
```

**For FAT32/VFAT partitions:**
```
uid=1000,gid=1000,umask=022
```

**For ext4 partitions:**
```
defaults,user,noauto,nofail
```

## Password-less Local Partition Mounting

One of the key features of this tool is enabling password-less access to your local partitions. Here's how it works:

### The Problem

By default, Linux requires root/sudo privileges to mount partitions, which means:
- You need to enter your password every time you access a partition
- File managers may prompt for authentication
- Automatic mounting at boot may fail or require manual intervention

### The Solution

Configure partitions with the `user` and `noauto` options in `/etc/fstab`:

1. **user option**: Allows regular (non-root) users to mount and unmount the partition
2. **noauto option**: Prevents automatic mounting at boot, avoiding password prompts during startup
3. **UUID**: Ensures the partition is identified correctly even if device names change

### How to Use After Configuration

Once you've added a local partition mount with the recommended settings:

**In File Manager:**
- The partition will appear in your file manager (if `x-gvfs-show` option is used)
- Simply click on it to mount - no password required
- Click eject/unmount when done

**From Command Line:**
```bash
# Mount the partition
mount /mnt/your_mountpoint

# Unmount when done
umount /mnt/your_mountpoint
```

No `sudo` needed!

### Example Configuration

For a typical data partition (ext4):
- Device: `UUID=1234-5678-90ab-cdef` (recommended over `/dev/sdb1`)
- Mount Point: `/mnt/data`
- Filesystem: `ext4`
- Options: `user,noauto,nofail,x-gvfs-show`

This allows you to access your partition anytime without passwords while keeping your system secure.

## Security Considerations

### Network Share Password Storage

**⚠️ Warning:** Storing passwords in `/etc/fstab` keeps them in plain text, which is a security risk.

**Recommended Alternative - Credentials File:**

1. Create a credentials file:
```bash
sudo nano /root/.smbcredentials
```

2. Add your credentials:
```
username=your_username
password=your_password
domain=your_domain
```

3. Secure the file:
```bash
sudo chmod 600 /root/.smbcredentials
```

4. In the mount options, instead of entering password in the GUI, add to "Additional Options":
```
credentials=/root/.smbcredentials
```

And leave the password field empty in the GUI.

## Backups

Every time you make changes, the application automatically creates a backup of `/etc/fstab`:

- Location: `/etc/fstab.backup.YYYYMMDD_HHMMSS`
- Example: `/etc/fstab.backup.20260118_143022`

To restore a backup:
```bash
sudo cp /etc/fstab.backup.20260118_143022 /etc/fstab
```

## Troubleshooting

### Permission Denied

**Problem:** "Permission denied" errors when opening the application.

**Solution:** Make sure to run with sudo:
```bash
sudo python3 samba_mount_manager.py
```

### Mount Fails

**Problem:** Test mount fails or mount doesn't work at boot.

**Common causes:**
1. **Network not ready**: Add `_netdev` to options (in Additional Options field)
2. **Wrong credentials**: Double-check username/password/domain
3. **Firewall**: Check if SMB ports (445, 139) are open
4. **SMB version**: Try adding `vers=3.0` or `vers=2.0` to options
5. **Mount point doesn't exist**: The app creates it, but check permissions

### Testing Mounts Manually

```bash
# Test mount manually
sudo mount -t cifs //server/share /mnt/test -o username=user,password=pass

# Check if it's mounted
mount | grep cifs

# Unmount
sudo umount /mnt/test
```

### Viewing System Logs

```bash
# Check system logs for mount errors
sudo journalctl -xe | grep mount
sudo dmesg | grep -i cifs
```

## Example Configurations

### Basic Home Network Share
```
Server: //192.168.1.10/shared
Mount Point: /mnt/nas
Username: myuser
Password: mypassword
```

### Domain Share with Credentials File
```
Server: //fileserver.company.local/documents
Mount Point: /mnt/company_docs
Additional Options: credentials=/root/.smbcredentials,_netdev
```

### Share for All Users
```
Server: //server/public
Mount Point: /mnt/public
Username: guest
Password: (empty)
✓ Allow regular users to mount
Additional Options: file_mode=0777,dir_mode=0777
```

## Uninstalling

To remove the application:

```bash
rm samba_mount_manager.py
rm requirements.txt
rm README.md
```

Your `/etc/fstab` will remain unchanged unless you manually remove the mount entries using the application.

## Technical Details

- **Language**: Python 3
- **GUI Framework**: GTK 3 (via PyGObject)
- **Configuration File**: `/etc/fstab`
- **Filesystem Type**: CIFS (Common Internet File System)

## License

This tool is provided as-is for managing Samba mounts on Linux systems.

## Support

Common issues and solutions:
- Check logs: `journalctl -xe`
- Verify network connectivity: `ping server_ip`
- Test manual mount first before adding to fstab
- Ensure samba-client/cifs-utils is installed: `sudo apt install cifs-utils`

## Contributing

Feel free to suggest improvements or report issues!
