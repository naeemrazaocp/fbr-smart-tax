# FBR Smart ERP — Ubuntu 24.04 production deployment

This guide describes a single-VPS Docker Compose deployment using MySQL 8.4, Redis 7, Django/Gunicorn, React and Caddy. Caddy obtains and renews HTTPS certificates automatically after the domain DNS points to this VPS and inbound ports 80/443 are reachable.

## Before deployment
- Use a supported Ubuntu 24.04 VPS with public IPv4. A practical starting point is 2 vCPU / 4 GB RAM; size according to actual load.
- Point a domain/subdomain A record to the VPS public IP. Configure AAAA only if IPv6 is correctly routed.
- Allow inbound TCP 22 (preferably restricted to your IP), TCP 80 and TCP 443 in both provider and host firewalls.
- Do not expose MySQL 3306 or Redis 6379 publicly.
- Configure encrypted off-VPS backups and SMTP before onboarding users.
- Do not use real taxpayer/accounting data until security review, restore testing, statutory validation and acceptance testing are complete.

## 1. Install Docker
```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y ca-certificates curl git ufw
```
Install Docker Engine and the Compose plugin using Docker's current official Ubuntu instructions: https://docs.docker.com/engine/install/ubuntu/
Verify:
```bash
docker --version
docker compose version
```

## 2. Firewall
Keep SSH allowed before enabling the firewall:
```bash
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable
sudo ufw status
```
Adjust SSH rule if using a custom port. Apply equivalent provider firewall rules.

## 3. Clone repository
```bash
sudo mkdir -p /opt/fbr-smart-erp
sudo chown "$USER":"$USER" /opt/fbr-smart-erp
git clone https://github.com/naeemrazaocp/fbr-smart-tax.git /opt/fbr-smart-erp
cd /opt/fbr-smart-erp
```
Deploy a reviewed release/commit, not unreviewed future changes to main.

## 4. Configure private environment
```bash
cp .env.production.example .env.production
chmod 600 .env.production
nano .env.production
```
Set APP_DOMAIN to the real DNS name and replace every placeholder. Generate a Django secret with:
```bash
python3 -c "import secrets; print(secrets.token_urlsafe(64))"
```
Use different strong MySQL app/root passwords. Configure real SMTP details. Never commit or share the real file. Ensure DNS resolves to this VPS before starting Caddy.

## 5. Validate and start
```bash
docker compose --env-file .env.production -f docker-compose.production.yml config
docker compose --env-file .env.production -f docker-compose.production.yml build
docker compose --env-file .env.production -f docker-compose.production.yml up -d
docker compose --env-file .env.production -f docker-compose.production.yml ps
```
Backend startup applies committed migrations and collects static files before Gunicorn starts. Caddy serves the React app, proxies /api/ and /admin/ to Django, serves /static/ and manages HTTPS.

## 6. Verify
```bash
docker compose --env-file .env.production -f docker-compose.production.yml logs --tail=150 backend
docker compose --env-file .env.production -f docker-compose.production.yml logs --tail=150 web
curl -I https://YOUR_DOMAIN/
curl -fsS https://YOUR_DOMAIN/api/v1/health/
```
Replace YOUR_DOMAIN with APP_DOMAIN. Confirm certificate validity and test registration, login and workflows using a non-production test tenant.

## 7. Operations and production gates
- Create scheduled encrypted MySQL backups off-VPS and periodically test restoration in a separate environment.
- Monitor disk, memory, CPU, certificate renewal, container health, logs and database capacity.
- This is a single-VPS baseline, not high availability.
- Celery workers are not included; background-task execution is not yet wired into the current application runtime.
- Configure log rotation, monitoring/alerting, backup retention, restore drills, OS patching and incident procedures.
- Review tenant isolation, authorization, security headers, rate limits, secret rotation, dependencies and penetration-test findings before customer onboarding.
- Independently validate accounting/tax workflows and Pakistan statutory/FBR behavior. FBR digital invoicing API access/certification is separate from deploying this ERP.
- Never run `docker compose down -v`; it deletes persistent named volumes. Back up before upgrades and review migrations before applying them.
