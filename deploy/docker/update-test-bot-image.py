"""Replace only the named 1080 RC2 test Bot, retaining its mounts and rollback."""

import json
import subprocess


def main() -> None:
    name = "xdsh-tg-rc2-test"
    image = "xdsh-test:0.2.2-rc.5-litellm-name-20260916"
    old = name + "-before-litellm-name"
    spec = json.loads(subprocess.check_output(["docker", "inspect", name]))[0]
    check = subprocess.check_output(
        [
            "docker",
            "exec",
            name,
            "python3",
            "-c",
            "import sqlite3; "
            "c=sqlite3.connect('file:/state/telegram/delivery/ledger.sqlite3?mode=ro',uri=True); "
            "print(c.execute(\"select count(*) from turns where status='running'\").fetchone()[0])",
        ],
        text=True,
    ).strip()
    if check != "0":
        raise SystemExit("Test Bot has an active task; cutover refused")
    subprocess.run(["docker", "image", "inspect", image], check=True, stdout=subprocess.DEVNULL)
    args = [
        "docker",
        "create",
        "--name",
        name,
        "--read-only",
        "--user",
        "1000:1000",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges:true",
        "--cpus",
        "2",
        "--memory",
        "4g",
        "--pids-limit",
        "512",
        "--restart",
        "no",
        "--log-opt",
        "max-size=10m",
        "--log-opt",
        "max-file=2",
        "--network",
        spec["HostConfig"]["NetworkMode"],
    ]
    for key, value in spec["HostConfig"]["Tmpfs"].items():
        args += ["--tmpfs", key + ":" + value]
    for host in spec["HostConfig"]["ExtraHosts"]:
        args += ["--add-host", host]
    for mount in spec["Mounts"]:
        assert mount["Type"] == "bind"
        value = "type=bind,src=" + mount["Source"] + ",dst=" + mount["Destination"]
        args += ["--mount", value + ("" if mount["RW"] else ",readonly")]
    for value in spec["Config"]["Env"]:
        args += ["--env", value]
    args += ["--env", "XDSH_STT_LOCAL_BRIDGE=1",
             "--env", "XDSH_WORKSPACE_SCOPE=owner",
             "--env", "XDSH_PUBLIC_WEB_ENABLED=1"]
    if not any(mount["Destination"] == "/run/secrets/xdsh-stt-token" for mount in spec["Mounts"]):
        args += ["--mount",
                 "type=bind,src=/home/william/agent-stack/secrets/stt_token,"
                 "dst=/run/secrets/xdsh-stt-token,readonly"]
    entrypoint = spec["Config"].get("Entrypoint") or []
    if entrypoint:
        # Docker inspect may split the same launch argv differently from the
        # image default. Preserve it instead of accidentally applying it twice.
        args += ["--entrypoint", entrypoint[0], image, *entrypoint[1:],
                 *spec["Config"]["Cmd"]]
    else:
        args += ["--entrypoint", "", image, *spec["Config"]["Cmd"]]
    subprocess.run(["docker", "stop", "--time", "30", name], check=True)
    subprocess.run(["docker", "rename", name, old], check=True)
    subprocess.run(args, check=True, stdout=subprocess.DEVNULL)
    subprocess.run(["docker", "start", name], check=True)
    print("Test Bot image replaced; previous container retained stopped")


if __name__ == "__main__":
    main()
