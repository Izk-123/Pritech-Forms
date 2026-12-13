#!/bin/bash
# ============================================================================
# Deploy Formly (Pritech-Forms) -> forms.pritechmw.com
# ============================================================================
set -e

# ---- config ---------------------------------------------------------------
REPO_URL="https://github.com/Izk-123/Pritech-Forms.git"
PROJECT_DIR="/home/project/Pritech-Forms"
DOMAIN="forms.pritechmw.com"
SERVER_IP="204.168.251.91"
SERVICE="gunicorn-forms"
DB_NAME="forms_db"
DB_USER="forms_user"
LE_EMAIL="admin@pritechmw.com"                    # certbot registration email
# ---------------------------------------------------------------------------

echo "=== 1. System libraries for Pillow / reportlab ==="
sudo apt update
sudo apt install -y libjpeg-dev zlib1g-dev libfreetype6-dev \
    liblcms2-dev libwebp-dev libopenjp2-7-dev libtiff5-dev dnsutils

echo "=== 2. Clone / update code ==="
if [ ! -d "$PROJECT_DIR" ]; then
    git clone "$REPO_URL" "$PROJECT_DIR"
else
    cd "$PROJECT_DIR" && git pull origin main
fi
cd "$PROJECT_DIR"

echo "=== 3. Virtualenv + requirements ==="
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt

echo "=== 4. PostgreSQL database & user (Idempotent) ==="
# Check if .env exists to reuse the existing password. If not, generate a new one.
if [ -f "$PROJECT_DIR/.env" ]; then
    DB_PASS=$(grep -oP '^DATABASE_URL=postgres://forms_user:\K[^@]+' "$PROJECT_DIR/.env" || true)
fi

# If DB_PASS is still empty (no .env or parsing failed), generate a new one
if [ -z "$DB_PASS" ]; then
    DB_PASS=$(openssl rand -hex 24)
fi

# Create DB if it doesn't exist
sudo -u postgres psql -tc "SELECT 1 FROM pg_database WHERE datname = '$DB_NAME'" | grep -q 1 || sudo -u postgres psql -c "CREATE DATABASE $DB_NAME;"

# Create User if it doesn't exist, then ALTER to ensure password matches .env
sudo -u postgres psql -tc "SELECT 1 FROM pg_roles WHERE rolname = '$DB_USER'" | grep -q 1 || sudo -u postgres psql -c "CREATE USER $DB_USER WITH PASSWORD '$DB_PASS';"
sudo -u postgres psql -c "ALTER USER $DB_USER WITH PASSWORD '$DB_PASS';"
sudo -u postgres psql -c "GRANT ALL PRIVILEGES ON DATABASE $DB_NAME TO $DB_USER;"
sudo -u postgres psql -d "$DB_NAME" -c "GRANT ALL ON SCHEMA public TO $DB_USER;"

echo "=== 5. Generate .env (Only if it doesn't exist) ==="
if [ ! -f "$PROJECT_DIR/.env" ]; then
    echo "Creating new .env file..."
    SECRET_KEY=$(python -c "import secrets; print(secrets.token_urlsafe(50))")
    cat > "$PROJECT_DIR/.env" <<EOF
DJANGO_DEBUG=False
DJANGO_SECRET_KEY=$SECRET_KEY
DJANGO_ALLOWED_HOSTS=$DOMAIN,$SERVER_IP
DJANGO_CSRF_TRUSTED_ORIGINS=https://$DOMAIN
DJANGO_SSL_REDIRECT=True
DJANGO_HSTS_SECONDS=3600
DATABASE_URL=postgres://$DB_USER:$DB_PASS@localhost:5432/$DB_NAME
DATABASE_SSL_REQUIRE=False
EOF
    chmod 600 "$PROJECT_DIR/.env"
else
    echo ".env already exists. Skipping generation to preserve secrets."
    # Ensure the existing .env is updated with the new domain if it changed
    sed -i "s|DJANGO_ALLOWED_HOSTS=.*|DJANGO_ALLOWED_HOSTS=$DOMAIN,$SERVER_IP|g" "$PROJECT_DIR/.env"
    sed -i "s|DJANGO_CSRF_TRUSTED_ORIGINS=.*|DJANGO_CSRF_TRUSTED_ORIGINS=https://$DOMAIN|g" "$PROJECT_DIR/.env"
fi

echo "=== 6. Migrate / collectstatic ==="
# Load .env into the current shell so manage.py can read it
set -a
source "$PROJECT_DIR/.env"
set +a

python manage.py migrate
python manage.py collectstatic --noinput

# Create superuser only if one doesn't exist
echo "Checking for existing superuser..."
if ! python manage.py shell -c "from django.contrib.auth import get_user_model; User = get_user_model(); print(User.objects.filter(is_superuser=True).exists())" | grep -q "True"; then
    echo "No superuser found. Please create one:"
    python manage.py createsuperuser
else
    echo "Superuser already exists. Skipping."
fi

echo "=== 7. Create systemd unit ==="
sudo tee /etc/systemd/system/${SERVICE}.service > /dev/null <<EOF
[Unit]
Description=Gunicorn for Formly (${DOMAIN})
After=network.target

[Service]
User=root
Group=root
WorkingDirectory=${PROJECT_DIR}
Environment="PATH=${PROJECT_DIR}/venv/bin"
EnvironmentFile=${PROJECT_DIR}/.env
ExecStart=${PROJECT_DIR}/venv/bin/gunicorn --workers 3 --bind unix:${PROJECT_DIR}/gunicorn.sock config.wsgi:application

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable ${SERVICE}
sudo systemctl restart ${SERVICE}

echo "=== 8. Nginx vhost (HTTP only) ==="
# Remove old nginx config if domain changed
sudo rm -f /etc/nginx/sites-enabled/forms.pritechhost.com
sudo rm -f /etc/nginx/sites-available/forms.pritechhost.com

sudo tee /etc/nginx/sites-available/${DOMAIN} > /dev/null <<EOF
server {
    listen 80;
    server_name ${DOMAIN};
    client_max_body_size 25M;

    location / {
        include proxy_params;
        proxy_pass http://unix:${PROJECT_DIR}/gunicorn.sock;
    }
}
EOF

sudo ln -sf /etc/nginx/sites-available/${DOMAIN} /etc/nginx/sites-enabled/${DOMAIN}
sudo nginx -t
sudo systemctl reload nginx

echo "=== 9. Certbot (TLS) ==="
# Check if DNS resolves to our IP before asking for cert
if dig +short ${DOMAIN} | grep -q "${SERVER_IP}"; then
    echo "DNS resolves correctly. Requesting SSL certificate..."
    sudo certbot --nginx -d ${DOMAIN} \
        --non-interactive --agree-tos -m "$LE_EMAIL" --redirect || echo "⚠️ Certbot failed (maybe cert already exists or rate limit). Check manually."
else
    echo "⚠️ WARNING: DNS for ${DOMAIN} does NOT point to ${SERVER_IP} yet."
    echo "Skipping SSL setup. Run this command later once DNS propagates:"
    echo "sudo certbot --nginx -d ${DOMAIN} --non-interactive --agree-tos -m $LE_EMAIL --redirect"
fi

echo "=== 10. Final status checks ==="
sudo systemctl status ${SERVICE} --no-pager || true
sudo systemctl reload nginx

echo
echo "==============================================================="
echo " DONE → http://${DOMAIN} (or https:// if certbot succeeded)"
echo " Admin → http://${DOMAIN}/admin/"
echo "==============================================================="
