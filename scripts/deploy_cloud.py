"""Package and deploy a MindNook cloud release over SSH."""

import argparse
import os
import shlex
import subprocess
import sys
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = Path("dist/cloud-release/MindNook-cloud-src.tar.gz")
PACK_SCRIPT = Path("scripts/pack_cloud_release.py")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="root@8.153.183.57")
    parser.add_argument("--key", default=os.path.expandvars(r"%USERPROFILE%\.ssh\id_ed25519_mindnook"))
    parser.add_argument("--remote-dir", default="/opt/mindnook")
    parser.add_argument("--health-url", default="https://mindnook.cn/api/health")
    parser.add_argument("--skip-pack", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    remote_dir = shlex.quote(args.remote_dir)
    archive_name = ARCHIVE.name
    temporary_name = f"{archive_name}.tmp"
    ssh_options = ["-o", "BatchMode=yes", "-i", args.key]
    upload = f"cd {remote_dir} && cat > {temporary_name} && mv -f {temporary_name} {archive_name}"
    update = f"cd {remote_dir} && tar -xzf {archive_name} --overwrite && bash scripts/update_cloud.sh"

    if args.dry_run:
        pack = f"skip packing (reuse {ARCHIVE.as_posix()})" if args.skip_pack else f"pack with {PACK_SCRIPT.as_posix()}"
        print(f"1. {pack}")
        print(f"2. ssh {args.host} (stream {ARCHIVE.as_posix()} over stdin): {upload}")
        print(f"3. ssh -n {args.host}: {update}")
        print(f"4. Health check: {args.health_url}")
        return 0

    try:
        if not args.skip_pack:
            subprocess.run([sys.executable, str(PACK_SCRIPT)], cwd=ROOT, check=True)
        with (ROOT / ARCHIVE).open("rb") as archive:
            subprocess.run(
                ["ssh", *ssh_options, "--", args.host, upload], stdin=archive, timeout=240, check=True,
            )
        subprocess.run(
            ["ssh", "-n", *ssh_options, "--", args.host, update],
            stdin=subprocess.DEVNULL, timeout=300, check=True,
        )
        with urlopen(args.health_url, timeout=15) as response:
            print(f"Health check: HTTP {response.status}")
            return 0 if 200 <= response.status < 300 else 1
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        print(f"Deployment failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
