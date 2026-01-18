#!/bin/bash
# Installation script for Mount Manager

set -e

echo "Installing Mount Manager..."

# Check if running as root
if [ "$EUID" -ne 0 ]; then 
    echo "Please run with sudo: sudo ./install.sh"
    exit 1
fi

# Detect Linux distribution
if [ -f /etc/os-release ]; then
    . /etc/os-release
    DISTRO=$ID
    DISTRO_LIKE=$ID_LIKE
else
    echo "Cannot detect Linux distribution"
    exit 1
fi

# Function to check if a command exists
command_exists() {
    command -v "$1" &> /dev/null
}

# Function to check Python packages
check_python_package() {
    python3 -c "import $1" &> /dev/null
}

# Check dependencies
echo "Checking dependencies..."
MISSING_DEPS=()

# Check for Python 3
if ! command_exists python3; then
    MISSING_DEPS+=("python3")
fi

# Check for PyGObject
if ! check_python_package gi; then
    MISSING_DEPS+=("python3-gobject")
fi

# Check for GTK 3
if ! python3 -c "import gi; gi.require_version('Gtk', '3.0'); from gi.repository import Gtk" &> /dev/null; then
    MISSING_DEPS+=("gtk3")
fi

# Check for cifs-utils
if ! command_exists mount.cifs; then
    MISSING_DEPS+=("cifs-utils")
fi

# If dependencies are missing, offer to install them
if [ ${#MISSING_DEPS[@]} -gt 0 ]; then
    echo ""
    echo "Missing dependencies detected:"
    for dep in "${MISSING_DEPS[@]}"; do
        echo "  - $dep"
    done
    echo ""
    read -p "Would you like to install missing dependencies? (y/n): " -n 1 -r
    echo ""
    
    if [[ $REPLY =~ ^[Yy]$ ]]; then
        echo "Installing dependencies..."
        
        case "$DISTRO" in
            fedora|rhel|centos|nobara)
                dnf install -y python3-gobject gtk3 cifs-utils
                ;;
            ubuntu|debian|linuxmint|pop)
                apt update
                apt install -y python3-gi python3-gi-cairo gir1.2-gtk-3.0 cifs-utils
                ;;
            arch|manjaro|endeavouros)
                pacman -Sy --noconfirm python-gobject gtk3 cifs-utils
                ;;
            opensuse*|sles)
                zypper install -y python3-gobject python3-gobject-Gdk typelib-1_0-Gtk-3_0 cifs-utils
                ;;
            alpine)
                apk add py3-gobject3 gtk+3.0 cifs-utils
                ;;
            gentoo)
                emerge -av dev-python/pygobject x11-libs/gtk+ net-fs/cifs-utils
                ;;
            void)
                xbps-install -Sy python3-gobject gtk+3 cifs-utils
                ;;
            *)
                # Try to detect based on ID_LIKE
                if [[ "$DISTRO_LIKE" == *"debian"* ]]; then
                    apt update
                    apt install -y python3-gi python3-gi-cairo gir1.2-gtk-3.0 cifs-utils
                elif [[ "$DISTRO_LIKE" == *"fedora"* ]] || [[ "$DISTRO_LIKE" == *"rhel"* ]]; then
                    dnf install -y python3-gobject gtk3 cifs-utils
                elif [[ "$DISTRO_LIKE" == *"arch"* ]]; then
                    pacman -Sy --noconfirm python-gobject gtk3 cifs-utils
                else
                    echo "Unsupported distribution: $DISTRO"
                    echo "Please install the following packages manually:"
                    echo "  - Python 3"
                    echo "  - PyGObject (python3-gobject or python-gobject)"
                    echo "  - GTK 3"
                    echo "  - cifs-utils"
                    exit 1
                fi
                ;;
        esac
        
        echo "Dependencies installed successfully!"
        echo ""
    else
        echo "Installation cancelled. Please install dependencies manually."
        exit 1
    fi
else
    echo "All dependencies are satisfied!"
fi

# Get the script directory
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"

# Install Python script
echo "Installing application to /usr/local/bin..."
cp "$SCRIPT_DIR/mount_manager.py" /usr/local/bin/mount-manager
chmod +x /usr/local/bin/mount-manager

# Install desktop file
echo "Installing desktop launcher..."
cp "$SCRIPT_DIR/mount-manager.desktop" /usr/share/applications/
chmod 644 /usr/share/applications/mount-manager.desktop

# Update desktop database
if command -v update-desktop-database &> /dev/null; then
    update-desktop-database /usr/share/applications/
fi

echo ""
echo "Installation complete!"
echo ""
echo "You can now launch the application from your application menu"
echo "or run it from terminal with: sudo mount-manager"
echo ""
