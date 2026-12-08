"""One-off idle-only test Bot cutover; run on ubuntu-1080, preserve rollback."""
import json
import subprocess


def main() -> None:
    name = "xdsh-tg-rc2-test"
    image = "xdsh-test:0.2.2-rc.5-decision-integrated-20260919"
    staged = name + "-integrated-staged"
    old = name + "-before-integrated-20260919"
    spec = json.loads(subprocess.check_output(["docker", "inspect", name]))[0]
    if spec["Config"]["Image"] != "xdsh-test:0.2.2-rc.5-decision-nonblocking-20260919":
        raise SystemExit("Unexpected baseline; refused")
    check = subprocess.check_output([
        "docker", "exec", name, "python3", "-c",
        "import sqlite3; "
        "c=sqlite3.connect('file:/state/telegram/delivery/ledger.sqlite3?mode=ro',uri=True); "
        "print(c.execute(\"select count(*) from turns where status='running'\").fetchone()[0])",
    ], text=True).strip()
    if check != "0":
        raise SystemExit("Active task; refused")
    subprocess.run(["docker", "image", "inspect", image], check=True,
                   stdout=subprocess.DEVNULL)
    for reserved in (staged, old):
        if subprocess.run(["docker", "inspect", reserved], capture_output=True).returncode == 0:
            raise SystemExit("Reserved cutover name exists; refused")
    host = spec["HostConfig"]
    args = ["docker", "create", "--name", staged, "--read-only", "--user", "1000:1000",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true",
            "--cpus", "2", "--memory", "4g", "--pids-limit", "512", "--restart", "no",
            "--log-opt", "max-size=10m", "--log-opt", "max-file=2",
            "--network", host["NetworkMode"]]
    for key, value in (host.get("Tmpfs") or {}).items():
        args += ["--tmpfs", key + ":" + value]
    for entry in host.get("ExtraHosts") or []:
        args += ["--add-host", entry]
    for mount in spec["Mounts"]:
        if mount["Type"] != "bind":
            raise SystemExit("Unexpected mount type; refused")
        args += ["--mount", "type=bind,src=" + mount["Source"]
                 + ",dst=" + mount["Destination"] + ("" if mount["RW"] else ",readonly")]
    for value in spec["Config"]["Env"]:
        if not value.startswith("XDSH_DECISION_MODE="):
            args += ["--env", value]
    args += ["--env", "XDSH_DECISION_MODE=integrated"]
    ep = spec["Config"].get("Entrypoint") or []
    args += (["--entrypoint", ep[0], image, *ep[1:], *spec["Config"]["Cmd"]] if ep
             else ["--entrypoint", "", image, *spec["Config"]["Cmd"]])
    # Never let an exception print docker arguments containing inherited secrets.
    if subprocess.run(args, capture_output=True).returncode:
        raise SystemExit("Staging failed; existing Bot untouched")
    subprocess.run(["docker", "stop", "--timeout", "30", name], check=True)
    subprocess.run(["docker", "rename", name, old], check=True)
    try:
        subprocess.run(["docker", "rename", staged, name], check=True)
        subprocess.run(["docker", "start", name], check=True)
    except subprocess.CalledProcessError:
        subprocess.run(["docker", "stop", name], capture_output=True)
        subprocess.run(["docker", "rename", name, staged], capture_output=True)
        subprocess.run(["docker", "rename", old, name], check=True)
        subprocess.run(["docker", "start", name], check=True)
        raise SystemExit("Cutover failed; previous Bot restored") from None
    print("Integrated test Bot started; previous container retained")


if __name__ == "__main__":
    main()
