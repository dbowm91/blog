#!/usr/bin/env bash
set -e

# Paths are rooted at the repository, independent of the caller's working directory.
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

DEV=false
for arg in "$@"; do
    case "$arg" in
        --dev) DEV=true ;;
        *) echo "Unknown option: $arg"; echo "Usage: $0 [--dev]"; exit 1 ;;
    esac
done

echo "=== DevLog Setup ==="

PYTHON_VERSION=$(python3 --version 2>&1 | cut -d' ' -f2 | cut -d'.' -f1,2)
PYTHON_MAJOR=$(echo "$PYTHON_VERSION" | cut -d'.' -f1)
PYTHON_MINOR=$(echo "$PYTHON_VERSION" | cut -d'.' -f2)

if [ "$PYTHON_MAJOR" -lt 3 ] || { [ "$PYTHON_MAJOR" -eq 3 ] && [ "$PYTHON_MINOR" -lt 12 ]; }; then
    echo "Error: Python 3.12 or higher is required. Found: Python $PYTHON_VERSION"
    exit 1
fi

echo "Python version: $PYTHON_VERSION ✓"

if [ ! -d "venv" ]; then
    echo "Creating virtual environment..."
    python3 -m venv venv
else
    echo "Virtual environment already exists."
fi

echo "Activating virtual environment..."
source venv/bin/activate

echo "Upgrading pip..."
pip install --upgrade pip

if [ "$DEV" = true ]; then
    echo "Installing dependencies (dev)..."
    pip install -r requirements-dev.txt
else
    echo "Installing dependencies..."
    pip install -r requirements.txt
fi

if [ ! -f ".env" ]; then
    echo "Generating .env file..."
    SECRET_KEY=$(python3 -c "import secrets; print(secrets.token_hex(32))")
    cat > .env << EOF
# Required
SECRET_KEY=$SECRET_KEY

# Admin credentials
ADMIN_USERNAME=admin
ADMIN_PASSWORD=$(python3 -c "import secrets; print(secrets.token_hex(16))")

# SMTP (optional — leave blank to disable email)
SMTP_USER=
SMTP_PASSWORD=
EOF
    echo ".env file created with random SECRET_KEY and ADMIN_PASSWORD."
    echo "Review .env and update SMTP settings if needed."
else
    echo ".env file already exists. Skipping."
fi

# The database uses data/devlog.sqlite3, uploads use app/static/uploads, and the factory creates instance/.
mkdir -p data app/static/uploads

if [ ! -f "config.toml" ] && [ -f "config.toml.example" ]; then
    cp config.toml.example config.toml
    echo "Created config.toml from config.toml.example."
    echo "Review config.toml and adjust settings as needed."
fi

if [ -f ".env" ]; then
    set -a
    # shellcheck source=/dev/null
    source .env
    set +a
    echo "Environment variables loaded from .env."
fi

echo "Running database migrations..."
if ! FLASK_APP=run:app venv/bin/python -m flask db upgrade; then
    echo "Error: Database migrations failed."
    echo "Please fix the issue and run 'FLASK_APP=run:app venv/bin/python -m flask db upgrade' manually before starting the app."
    exit 1
fi

echo "Building frontend assets..."
if command -v npm &> /dev/null; then
    if ! ( npm ci && npm run build ); then
        echo "Warning: Frontend build failed. Admin UI may not work correctly."
        echo "Run 'npm ci && npm run build' manually to build frontend assets."
    fi
else
    echo "Warning: npm not found. Frontend assets not built."
    echo "Install Node.js and run 'npm ci && npm run build' to build frontend assets."
fi

echo ""
echo "=== Setup Complete ==="
echo ""
if [ "$DEV" = true ]; then
    echo "Dev dependencies installed (includes pytest)."
else
    echo "Production dependencies installed. For dev, rerun with: ./scripts/setup-dev.sh --dev"
fi
echo ""
echo "To start the application:"
echo "  venv/bin/python run.py"
echo ""
echo "Visit http://localhost:5000"
echo "Admin login at http://localhost:5000/admin/login"
