"""Checks the production overlay (docker-compose.prod.yml) on this machine.

HTTPS: runs the web image with web/nginx.https.conf, a throwaway self-signed certificate and a stub
backend, then checks the HTTP->HTTPS redirect, the ACME challenge path, TLS, HTTP/2, HSTS and the
/api/v1 proxy.

Backups: runs deploy/backup/backup-postgres.sh and backup-mongo.sh once against the shared dev
databases (read-only), restores each dump into a disposable ephurin_test_restore_* database,
compares content hashes with the source, then drops the disposable databases. The shared database
fingerprint is taken before and after and must not change.

Usage: python scripts/verify_deploy_https_backup.py --out <evidence dir>
Needs Docker with the dev stack running (docker compose up -d postgres mongodb) and the web and
backend images built (docker compose build web backend).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import uuid
from typing import Any, Callable, Dict, List

import httpx
import psycopg
from psycopg import sql
from pymongo import MongoClient

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from e2e_isolated_stack import (  # noqa: E402
    DEFAULT_ADMIN_PG_URL,
    DEFAULT_MONGO_BASE_URI,
    DEFAULT_SHARED_MONGO_DB,
    diff_fingerprints,
    fingerprint_mongo,
    fingerprint_postgres,
    fingerprint_shared,
)

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COMPOSE_NETWORK = os.environ.get("EPHURIN_COMPOSE_NETWORK", "novel_sharing_platform_default")
WEB_IMAGE = os.environ.get("EPHURIN_WEB_IMAGE", "novel_sharing_platform-web:latest")
BACKEND_IMAGE = os.environ.get("EPHURIN_BACKEND_IMAGE", "novel_sharing_platform-backend:latest")
PG_IMAGE = "pgvector/pgvector:pg16"
MONGO_IMAGE = "mongo:7"
STUB_BACKEND = (
    "require('http').createServer((q,s)=>{s.setHeader('content-type','application/json');"
    "s.end(JSON.stringify({stub:'backend',url:q.url,forwardedProto:q.headers['x-forwarded-proto']||null}))})"
    ".listen(4000)"
)


def run(cmd: List[str], log: List[str], check: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    log.append("$ " + " ".join(cmd))
    for stream in (proc.stdout, proc.stderr):
        if stream.strip():
            log.append(stream.rstrip())
    log.append(f"exit {proc.returncode}")
    if check and proc.returncode != 0:
        raise RuntimeError(f"command failed ({proc.returncode}): {' '.join(cmd[:4])}")
    return proc


def docker_path(path: str) -> str:
    return os.path.abspath(path).replace("\\", "/")


def make_certificate(cert_dir: str) -> str:
    """Self-signed certificate for localhost/127.0.0.1. Returns the path to use as a CA file."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    import ipaddress

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name).issuer_name(name).public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(minutes=5)).not_valid_after(now + dt.timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([
            x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    fullchain = os.path.join(cert_dir, "fullchain.pem")
    with open(fullchain, "wb") as f:
        f.write(cert.public_bytes(serialization.Encoding.PEM))
    with open(os.path.join(cert_dir, "privkey.pem"), "wb") as f:
        f.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                  serialization.NoEncryption()))
    return fullchain


def wait_port(port: int, timeout: float = 30) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=1):
                return
        except OSError:
            time.sleep(0.5)
    raise RuntimeError(f"port {port} did not open")


class Checks:
    def __init__(self) -> None:
        self.items: List[Dict[str, Any]] = []

    def add(self, check_id: str, title: str, fn: Callable[[], tuple]) -> None:
        try:
            ok, detail = fn()
            status = "PASS" if ok else "FAIL"
        except Exception as exc:  # recorded, never hidden
            status, detail = "FAIL", {"error": f"{type(exc).__name__}: {exc}"}
        self.items.append({"id": check_id, "title": title, "status": status, "detail": detail})
        print(f"{status:4} {check_id} {title}", flush=True)


def https_checks(checks: Checks, work: str, log: List[str], http_port: int, https_port: int) -> None:
    tag = uuid.uuid4().hex[:8]
    network, backend, web = f"sys09-{tag}", f"sys09-backend-{tag}", f"sys09-web-{tag}"
    cert_dir = os.path.join(work, "certs")
    acme_dir = os.path.join(work, "certbot-www", ".well-known", "acme-challenge")
    os.makedirs(cert_dir)
    os.makedirs(acme_dir)
    with open(os.path.join(acme_dir, "probe"), "w", encoding="utf-8") as f:
        f.write("acme-probe-" + tag)
    cafile = make_certificate(cert_dir)
    conf = docker_path(os.path.join(REPO_ROOT, "web", "nginx.https.conf"))
    try:
        run(["docker", "network", "create", network], log)
        run(["docker", "run", "-d", "--name", backend, "--network", network, "--network-alias", "backend",
             "--entrypoint", "node", BACKEND_IMAGE, "-e", STUB_BACKEND], log)
        run(["docker", "run", "-d", "--name", web, "--network", network,
             "-p", f"127.0.0.1:{http_port}:80", "-p", f"127.0.0.1:{https_port}:443",
             "-v", f"{conf}:/etc/nginx/conf.d/default.conf:ro",
             "-v", f"{docker_path(cert_dir)}:/etc/nginx/certs:ro",
             "-v", f"{docker_path(os.path.join(work, 'certbot-www'))}:/var/www/certbot:ro",
             WEB_IMAGE], log)
        wait_port(https_port)

        def nginx_test():
            proc = run(["docker", "exec", web, "nginx", "-t"], log, check=False)
            version = run(["docker", "exec", web, "nginx", "-v"], log, check=False)
            return proc.returncode == 0, {"nginx_t": (proc.stderr or proc.stdout).strip().splitlines(),
                                          "version": (version.stderr or version.stdout).strip()}
        checks.add("HTTPS-01", "nginx -t chấp nhận web/nginx.https.conf", nginx_test)

        def redirect():
            r = httpx.get(f"http://127.0.0.1:{http_port}/novels?page=2", headers={"Host": "localhost"},
                          follow_redirects=False, timeout=10)
            location = r.headers.get("location")
            return r.status_code == 301 and location == "https://localhost/novels?page=2", {
                "status": r.status_code, "location": location}
        checks.add("HTTPS-02", "HTTP cổng 80 chuyển hướng 301 sang HTTPS, giữ đường dẫn", redirect)

        def acme():
            r = httpx.get(f"http://127.0.0.1:{http_port}/.well-known/acme-challenge/probe",
                          headers={"Host": "localhost"}, follow_redirects=False, timeout=10)
            return r.status_code == 200 and r.text == "acme-probe-" + tag, {"status": r.status_code}
        checks.add("HTTPS-03", "Đường dẫn ACME của Let's Encrypt vẫn trả qua HTTP", acme)

        def tls():
            ctx = ssl.create_default_context(cafile=cafile)
            ctx.set_alpn_protocols(["h2", "http/1.1"])
            with socket.create_connection(("127.0.0.1", https_port), timeout=10) as raw:
                with ctx.wrap_socket(raw, server_hostname="localhost") as tls_sock:
                    version, alpn = tls_sock.version(), tls_sock.selected_alpn_protocol()
            legacy = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            legacy.load_verify_locations(cafile)
            legacy.minimum_version = legacy.maximum_version = ssl.TLSVersion.TLSv1_2
            with socket.create_connection(("127.0.0.1", https_port), timeout=10) as raw:
                with legacy.wrap_socket(raw, server_hostname="localhost") as tls_sock:
                    tls12 = tls_sock.version()
            return version == "TLSv1.3" and alpn == "h2" and tls12 == "TLSv1.2", {
                "negotiated": version, "alpn": alpn, "tls1_2_client": tls12,
                "certificate_verified": True}
        checks.add("HTTPS-04", "TLS 1.3 và 1.2, chứng chỉ hợp lệ, HTTP/2", tls)

        def page():
            r = httpx.get(f"https://localhost:{https_port}/stories/some-slug", verify=cafile, timeout=10)
            hsts = r.headers.get("strict-transport-security")
            return r.status_code == 200 and 'id="root"' in r.text and bool(hsts), {
                "status": r.status_code, "hsts": hsts, "spa_fallback": 'id="root"' in r.text,
                "coop": r.headers.get("cross-origin-opener-policy")}
        checks.add("HTTPS-05", "Trang web qua HTTPS (fallback SPA) có header HSTS", page)

        def api():
            r = httpx.get(f"https://localhost:{https_port}/api/v1/health", verify=cafile, timeout=10)
            body = r.json()
            return (r.status_code == 200 and body.get("url") == "/api/v1/health"
                    and body.get("forwardedProto") == "https"
                    and bool(r.headers.get("strict-transport-security"))), {
                "status": r.status_code, "backend_saw": body, "hsts": r.headers.get("strict-transport-security")}
        checks.add("HTTPS-06", "/api/v1 qua HTTPS tới backend, X-Forwarded-Proto=https", api)
    finally:
        for name in (web, backend):
            run(["docker", "rm", "-f", name], log, check=False)
        run(["docker", "network", "rm", network], log, check=False)


def backup_checks(checks: Checks, work: str, log: List[str], shared: Dict[str, Any]) -> None:
    backups = os.path.join(work, "backups")
    for sub in ("postgres", "mongo"):
        os.makedirs(os.path.join(backups, sub))
    # An old dump that retention (BACKUP_KEEP_DAYS=7) must delete.
    stale = {"postgres": os.path.join(backups, "postgres", "ephurin-20000101T000000Z.dump"),
             "mongo": os.path.join(backups, "mongo", "ephurin-20000101T000000Z.archive.gz")}
    old = time.time() - 10 * 86400
    for path in stale.values():
        open(path, "wb").close()
        os.utime(path, (old, old))
    mount = f"{docker_path(backups)}:/backups"
    scripts = docker_path(os.path.join(REPO_ROOT, "deploy", "backup"))
    stamp = dt.datetime.now().strftime("%Y%m%d%H%M%S")

    def run_backup(kind: str) -> Dict[str, Any]:
        if kind == "postgres":
            env = ["-e", "PGHOST=postgres", "-e", "PGUSER=postgres", "-e", "PGPASSWORD=postgres",
                   "-e", "PGDATABASE=ephurin"]
            image, script = PG_IMAGE, "backup-postgres.sh"
        else:
            env = ["-e", "MONGO_URI=mongodb://mongodb:27017", "-e", "MONGO_DATABASE=ephurin"]
            image, script = MONGO_IMAGE, "backup-mongo.sh"
        proc = run(["docker", "run", "--rm", "--network", COMPOSE_NETWORK, *env,
                    "-e", "BACKUP_RUN_ONCE=1", "-e", "BACKUP_KEEP_DAYS=7",
                    "-v", f"{scripts}/{script}:/scripts/{script}:ro", "-v", mount,
                    "--entrypoint", "/bin/sh", image, f"/scripts/{script}"], log, check=False)
        files = sorted(os.listdir(os.path.join(backups, kind)))
        return {"exit": proc.returncode, "files": files, "stdout": proc.stdout.strip().splitlines()}

    def postgres_round_trip():
        result = run_backup("postgres")
        dumps = [f for f in result["files"] if f.endswith(".dump") and not f.startswith("ephurin-2000")]
        detail: Dict[str, Any] = {"backup": result, "stale_deleted": not os.path.exists(stale["postgres"]),
                                  "no_partial_file": not any(f.endswith(".part") for f in result["files"])}
        if result["exit"] != 0 or len(dumps) != 1:
            return False, detail
        detail["dump_bytes"] = os.path.getsize(os.path.join(backups, "postgres", dumps[0]))
        target = f"ephurin_test_restore_pg_{stamp}"
        admin = psycopg.connect(DEFAULT_ADMIN_PG_URL, autocommit=True)
        try:
            admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(target)))
            restore = run(["docker", "run", "--rm", "--network", COMPOSE_NETWORK, "-e", "PGPASSWORD=postgres",
                           "-v", mount, "--entrypoint", "pg_restore", PG_IMAGE, "-h", "postgres", "-U", "postgres",
                           "-d", target, "--no-owner", "--exit-on-error", f"/backups/postgres/{dumps[0]}"],
                          log, check=False)
            restored = fingerprint_postgres(DEFAULT_ADMIN_PG_URL.rsplit("/", 1)[0] + "/" + target)
            same = restored["tables"] == shared["postgres"]["tables"]
            detail.update({"restore_exit": restore.returncode, "restored_db": target,
                           "tables": len(restored["tables"]),
                           "rows": sum(t["rows"] for t in restored["tables"].values()),
                           "content_equal_to_source": same})
        finally:
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(target)))
            admin.close()
        detail["restored_db_dropped"] = True
        ok = (detail["restore_exit"] == 0 and detail["content_equal_to_source"] and detail["stale_deleted"]
              and detail["no_partial_file"] and detail["tables"] > 0)
        return ok, detail
    checks.add("BACKUP-01", "Sao lưu PostgreSQL bằng backup-postgres.sh, khôi phục ra DB tạm, nội dung trùng nguồn",
               postgres_round_trip)

    def mongo_round_trip():
        result = run_backup("mongo")
        dumps = [f for f in result["files"] if f.endswith(".archive.gz") and not f.startswith("ephurin-2000")]
        detail: Dict[str, Any] = {"backup": result, "stale_deleted": not os.path.exists(stale["mongo"]),
                                  "no_partial_file": not any(f.endswith(".part") for f in result["files"])}
        if result["exit"] != 0 or len(dumps) != 1:
            return False, detail
        detail["archive_bytes"] = os.path.getsize(os.path.join(backups, "mongo", dumps[0]))
        target = f"ephurin_test_restore_mongo_{stamp}"
        client = MongoClient(DEFAULT_MONGO_BASE_URI, serverSelectionTimeoutMS=5000)
        try:
            restore = run(["docker", "run", "--rm", "--network", COMPOSE_NETWORK, "-v", mount,
                           "--entrypoint", "mongorestore", MONGO_IMAGE, "--uri=mongodb://mongodb:27017",
                           f"--archive=/backups/mongo/{dumps[0]}", "--gzip",
                           f"--nsFrom={DEFAULT_SHARED_MONGO_DB}.*", f"--nsTo={target}.*"], log, check=False)
            restored = fingerprint_mongo(DEFAULT_MONGO_BASE_URI, target)
            same = restored["collections"] == shared["mongo"]["collections"]
            detail.update({"restore_exit": restore.returncode, "restored_db": target,
                           "collections": len(restored["collections"]),
                           "documents": sum(c["documents"] for c in restored["collections"].values()),
                           "content_equal_to_source": same})
        finally:
            client.drop_database(target)
            detail["restored_db_dropped"] = target not in client.list_database_names()
            client.close()
        ok = (detail["restore_exit"] == 0 and detail["content_equal_to_source"] and detail["stale_deleted"]
              and detail["no_partial_file"] and detail["collections"] > 0 and detail["restored_db_dropped"])
        return ok, detail
    checks.add("BACKUP-02", "Sao lưu MongoDB bằng backup-mongo.sh, khôi phục ra DB tạm, nội dung trùng nguồn",
               mongo_round_trip)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--http-port", type=int, default=18080)
    parser.add_argument("--https-port", type=int, default=18443)
    args = parser.parse_args()
    os.makedirs(args.out, exist_ok=True)
    log: List[str] = []
    checks = Checks()
    work = tempfile.mkdtemp(prefix="ephurin-sys09-")
    started = dt.datetime.now().astimezone()
    sha = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=REPO_ROOT).stdout.strip()
    before = fingerprint_shared()
    try:
        https_checks(checks, work, log, args.http_port, args.https_port)
        backup_checks(checks, work, log, before)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    after = fingerprint_shared()
    changed = diff_fingerprints(before, after)
    checks.items.append({"id": "SAFETY-01", "title": "Fingerprint DB dùng chung không đổi",
                         "status": "PASS" if not changed and before["sha256"] == after["sha256"] else "FAIL",
                         "detail": {"before": before["sha256"], "after": after["sha256"], "changed": changed}})
    print(f"{checks.items[-1]['status']:4} SAFETY-01 Fingerprint DB dùng chung không đổi", flush=True)
    passed = sum(1 for c in checks.items if c["status"] == "PASS")
    summary = {
        "tested_sha": sha, "started": started.isoformat(timespec="seconds"),
        "finished": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "images": {"web": WEB_IMAGE, "backend_stub": BACKEND_IMAGE, "postgres": PG_IMAGE, "mongo": MONGO_IMAGE},
        "passed": passed, "total": len(checks.items), "checks": checks.items,
        "not_covered": ["Uptime 99.9%: cần giám sát bên ngoài trên tên miền thật",
                        "Chứng chỉ thật của Let's Encrypt: cần tên miền công khai; ở đây dùng chứng chỉ tự ký"],
    }
    with open(os.path.join(args.out, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    with open(os.path.join(args.out, "commands.log"), "w", encoding="utf-8") as f:
        f.write("\n".join(log) + "\n")
    print(f"{passed}/{len(checks.items)} PASS", flush=True)
    return 0 if passed == len(checks.items) else 1


if __name__ == "__main__":
    sys.exit(main())
