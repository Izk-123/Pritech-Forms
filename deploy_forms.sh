#!/bin/bash
# ============================================================================
# Deploy Formly (forms_core / config project) -> forms.pritechhost.com
# ============================================================================
set -e

# ---- edit these if needed -------------------------------------------------
REPO_URL="git@github.com:Izk-123/forms-core.git"   # <-- REPLACE with your repo URL
PROJECT_DIR="/home/project/forms"
DOMAIN="forms.pritechhost.com"
SERVER_IP="204.168.251.91"
SERVICE="gunicorn-forms"
DB_NAME="forms_db"
DB_USER="forms_user"
LE_EMAIL="admin@pritechhost.com"                    # certbot registration email
# ---------------------------------------------------------------------------

echo "=== 1. Extra system packages (Pillow / reportlab need these) ==="
sudo apt update
sudo apt install -y libjpeg-dev zlib1g-dev libfreetype6-dev \
    liblcms2-dev libwebp-dev libopenjp2-7-dev libtiff5-dev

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

echo "=== 4. Create PostgreSQL database & user ==="
DB_PASS=$(openssl rand -hex 24)
sudo -u postgres psql -c "CREATE DATABASE $DB_NAME;"          || true
sudo -u postgres psql -c "CREATE USER $DB_USER WITH PASSWORD '$DB_PASS';" || true
sudo -u postgres psql -c "GRANT ALL PRIVILEGES ON DATABASE $DB_NAME TO $DB_USER;"
# PG15+ needs explicit schema grant
sudo -u postgres psql -d "$DB_NAME" -c "GRANT ALL ON SCHEMA public TO $DB_USER;"

echo "=== 5. Write .env (systemd will load this) ==="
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

echo "=== 6. Migrate / collectstatic / superuser ==="
# IMPORTANT: load .env into the current shell, otherwise manage.py falls
# back to SQLite + DEBUG=True (your settings.py reads os.environ directly)
set -a
source "$PROJECT_DIR/.env"
set +a

python manage.py migrate
python manage.py collectstatic --noinput
python manage.py createsuperuser   # interactive — creates the admin login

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

echo "=== 8. Nginx vhost (HTTP only, certbot adds TLS next) ==="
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

echo "=== 9. Certbot (Let's Encrypt TLS + HTTP->HTTPS redirect) ==="
sudo certbot --nginx -d ${DOMAIN} \
    --non-interactive --agree-tos -m "$LE_EMAIL" --redirect

echo "=== 10. Final status checks ==="
sudo systemctl status ${SERVICE} --no-pager || true
sudo systemctl reload nginx

echo
echo "==============================================================="
echo " DONE → https://${DOMAIN}"
echo " Admin → https://${DOMAIN}/admin/"
echo "==============================================================="