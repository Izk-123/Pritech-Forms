#!/bin/bash
set -e
cd /home/project/Pritech-Forms
source venv/bin/activate

git pull origin main
pip install -r requirements.txt

set -a; source .env; set +a
python manage.py migrate
python manage.py collectstatic --noinput

sudo systemctl restart gunicorn-forms
sudo systemctl reload nginx
sudo journalctl -u gunicorn-forms -n 30 --no-pager