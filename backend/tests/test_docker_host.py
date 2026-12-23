"""The Docker adapter against a separate machine: which archives build, which
port a student is given, the limits a container gets, and what the host has
room for."""

import io
import subprocess
import tarfile
import uuid
import zipfile

import pytest

from palestrix.config import get_settings
from palestrix.db import SessionLocal
from palestrix.models import Instance, InstanceState, LabTemplate, Tenant, User
from palestrix.orchestration import docker as adapter
from palestrix.orchestration.docker import DockerError, DockerProvider, build_context, pick_endpoint
from palestrix.providers import DemoProvider, register_provider
from palestrix.storage import get_storage

DOCKERFILE = b"FROM nginx:alpine\nCOPY index.html /usr/share/nginx/html/\nEXPOSE 80\n"
SITE = {"Dockerfile": DOCKERFILE, "index.html": b"<h1>hi</h1>"}


def _tar(files):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        for name, body in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(body)
            tar.addfile(info, io.BytesIO(body))
    return out.getvalue()


def _zip(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for name, body in files.items():
            archive.writestr(name, body)
    return out.getvalue()


def _contents(data):
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:*") as tar:
        return {m.name: tar.extractfile(m).read() for m in tar if m.isfile()}


def test_an_archive_that_is_already_a_context_is_untouched():
    data = _tar(SITE)
    assert build_context(data) is data


@pytest.mark.parametrize("pack", [_tar, _zip])
@pytest.mark.parametrize("folder", ["basic-website/", "./basic-website/", "a/b/"])
def test_a_project_folder_is_lifted_to_the_top(pack, folder):
    data = pack({folder + name: body for name, body in SITE.items()} | {"README.txt": b"outside"})
    assert _contents(build_context(data)) == SITE


def test_zip_with_the_dockerfile_at_the_top():
    assert _contents(build_context(_zip(SITE))) == SITE


def test_the_dockerfile_nearest_the_top_wins():
    data = _tar({"site/Dockerfile": DOCKERFILE, "site/db/Dockerfile": b"FROM x\n", "site/index.html": b"y"})
    assert _contents(build_context(data))["Dockerfile"] == DOCKERFILE


@pytest.mark.parametrize("data, why", [(b"nonsense", "not a readable"), (_tar({"docker-compose.yml": b"x"}), "no Dockerfile")])
def test_an_archive_that_cannot_build_says_why(data, why):
    with pytest.raises(DockerError, match=why):
        build_context(data)


@pytest.mark.parametrize("lines, gui, expected", [
    ("80/tcp -> 10.24.0.10:32768\n80/tcp -> [::]:32768\n", False, ("http", 32768)),
    ("22/tcp -> 0.0.0.0:49155\n", False, ("ssh", 49155)),
    ("80/tcp -> 0.0.0.0:1080\n22/tcp -> 0.0.0.0:1022\n", False, ("ssh", 1022)),
    ("22/tcp -> 0.0.0.0:1022\n5901/tcp -> 0.0.0.0:1590\n", True, ("vnc", 1590)),
    ("443/tcp -> 0.0.0.0:1443\n", False, ("https", 1443)),
    ("6379/tcp -> 0.0.0.0:1637\n53/udp -> 0.0.0.0:1053\n", False, ("tcp", 1637)),
])
def test_the_port_a_student_is_given(lines, gui, expected):
    assert pick_endpoint(lines, gui) == expected


def test_an_image_with_no_port_is_refused():
    with pytest.raises(DockerError, match="EXPOSE"):
        pick_endpoint("53/udp -> 0.0.0.0:1053\n", False)


class Cli:
    """The docker CLI, for one launch."""

    def __init__(self, running="true", ports="80/tcp -> 10.24.0.10:32768\n"):
        self.calls, self.running, self.ports = [], running, ports

    def __call__(self, args, input_bytes=None):
        self.calls.append(list(args))
        return {"run": "c0ffeec0ffee99\n", "port": self.ports, "inspect": f"{self.running}\n",
                "logs": "nginx: bad config\n", "info": f"{16 * 2**30}\n"}.get(args[0], "")

    def named(self, name):
        return [c for c in self.calls if c[0] == name]


def _launch(cli, **spec):
    slug = f"site-{uuid.uuid4().hex[:6]}:1.0"
    data = _tar(SITE)
    key = get_storage().put("lab-archives", f"templates/{slug.replace(':', '_')}/a.tar.gz", io.BytesIO(data), len(data))
    with SessionLocal() as db:
        owner = db.query(User.id).first()[0]
        template = LabTemplate(id=uuid.uuid4().hex, slug=slug, title="Site", kind="container", access_mode="no-gui",
                               archive_key=key, owner_id=owner, **spec)
        db.add(template)
        db.flush()
        instance = Instance(id=f"lab-{uuid.uuid4().hex[:6]}", template_id=template.id, owner_id=owner,
                            tenant_id="test-tenant", state=InstanceState.provisioning)
        db.add(instance)
        db.flush()
        DockerProvider(runner=cli).provision(db, instance, template)
        seen = (instance.proto, instance.port, instance.state), template.id
        db.rollback()
    return seen


def test_a_web_lab_gets_an_address_and_the_size_it_declared(client, teacher):
    cli = Cli()
    endpoint, template_id = _launch(cli, cpu=2, ram_gb=3)
    assert endpoint == ("http", 32768, InstanceState.running)
    run = cli.named("run")[0]
    limits = {flag: run[run.index(flag) + 1] for flag in ("--memory", "--memory-swap", "--cpus", "--pids-limit", "--cap-drop")}
    assert limits == {"--memory": "3g", "--memory-swap": "3g", "--cpus": "2", "--pids-limit": "512", "--cap-drop": "NET_RAW"}
    # A slug that is deleted and published again must not reuse the old image.
    assert run[-1].endswith(f":1.0-{template_id[:8]}")


def test_a_lab_that_starts_during_a_reconcile_pass_is_left_alone(client, teacher):
    """The first Track A run lost two labs to this, a second after they started."""
    with SessionLocal() as db:
        owner = db.query(User.id).first()[0]
        template = LabTemplate(slug=f"race-{uuid.uuid4().hex[:6]}:1.0", title="Race", kind="container", owner_id=owner)
        db.add(template)
        db.flush()

        def lab(state):
            row = Instance(id=f"lab-{uuid.uuid4().hex[:6]}", template_id=template.id, owner_id=owner,
                           tenant_id="test-tenant", state=state)
            db.add(row)
            db.flush()
            return row

        gone, starting = lab(InstanceState.running), lab(InstanceState.provisioning)

        class Racing(Cli):
            def __call__(self, args, input_bytes=None):
                if args[0] == "ps":  # listed while it was not there yet
                    starting.state = InstanceState.running
                    db.flush()
                    return ""
                return super().__call__(args)

        DockerProvider(runner=Racing()).reconcile(db)
        assert starting.state is InstanceState.running
        assert gone.state is InstanceState.expired and gone.destroyed_at is not None
        db.rollback()


def test_the_isolation_probe_runs_inside_the_lab(client):
    class Lab(Cli):
        answer = "open\n"

        def __call__(self, args, input_bytes=None):
            super().__call__(args)
            return {"ps": "c0ffee\n", "inspect": "172.20.1.2\n", "exec": self.answer,
                    "port": "443/tcp -> 10.24.0.10:32769\n80/tcp -> 10.24.0.10:32768\n"}[args[0]]

    cli, lab = Lab(), Instance(id="lab-1", port=32768)
    provider = DockerProvider(runner=cli)
    assert provider.lab_address(None, lab) == ("172.20.1.2", 80)
    assert provider.can_connect(None, lab, "172.20.2.2", 80) is True
    assert "172.20.2.2" in cli.named("exec")[0][-1]
    Lab.answer = "closed\n"
    assert provider.can_connect(None, lab, "172.20.2.2", 80) is False


def test_a_container_that_dies_at_once_is_a_failed_launch(client, teacher):
    cli = Cli(running="false")
    with pytest.raises(DockerError, match="bad config"):
        _launch(cli, cpu=1, ram_gb=1)
    assert cli.named("rm")


def test_a_container_without_a_port_is_removed(client, teacher):
    cli = Cli(ports="")
    with pytest.raises(DockerError, match="EXPOSE"):
        _launch(cli, cpu=1, ram_gb=1)
    assert cli.named("rm")


def test_tenant_subnets_can_be_left_to_docker(client, teacher, monkeypatch):
    with SessionLocal() as db:
        assert db.get(Tenant, "test-tenant").network_cidr
    cli = Cli()
    _launch(cli, cpu=1, ram_gb=1)
    assert "--subnet" in cli.named("network")[1]
    monkeypatch.setattr(get_settings(), "docker_tenant_subnets", False)
    cli = Cli()
    _launch(cli, cpu=1, ram_gb=1)
    create = cli.named("network")[1]
    assert "--subnet" not in create and "com.docker.network.bridge.enable_icc=false" in create


def test_the_docker_host_keeps_its_own_reserve(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "docker_reserved_ram_gb", 2.0)
    assert DockerProvider(runner=Cli()).lab_memory_gb() == 14
    monkeypatch.setattr(get_settings(), "docker_reserved_ram_gb", None)
    assert DockerProvider(runner=Cli()).lab_memory_gb() == 16 - get_settings().host_reserved_ram_gb


def test_the_cli_is_pointed_at_the_configured_host(monkeypatch):
    seen = {}

    def run(cmd, **kwargs):
        seen.update(cmd=cmd, env=kwargs["env"])
        return subprocess.CompletedProcess(cmd, 0, b"ok", b"")

    monkeypatch.setattr(adapter.subprocess, "run", run)
    monkeypatch.setattr(get_settings(), "docker_host", "ssh://labs@docker-labs")
    assert adapter._subprocess_runner(["version"]) == "ok"
    assert seen["env"]["DOCKER_HOST"] == "ssh://labs@docker-labs" and "PATH" in {k.upper() for k in seen["env"]}

    def missing(cmd, **kwargs):
        raise FileNotFoundError("docker")

    monkeypatch.setattr(adapter.subprocess, "run", missing)
    with pytest.raises(DockerError):
        adapter._subprocess_runner(["version"])


@pytest.fixture()
def docker_active(client):
    register_provider(DockerProvider(runner=Cli()))
    yield
    register_provider(DemoProvider())


def test_publishing_refuses_an_archive_that_cannot_build(client, teacher, docker_active):
    def publish(data):
        return client.post("/api/v1/labs/templates", headers=teacher, files={"archive": ("a.zip", data)},
                           data={"slug": f"pub-{uuid.uuid4().hex[:6]}:1.0", "title": "Published", "kind": "container"})

    refused = publish(b"nonsense")
    assert refused.status_code == 422 and "not a readable" in refused.json()["detail"]
    made = publish(_zip(SITE))
    assert made.status_code == 201
    with SessionLocal() as db:
        bucket, _, key = db.get(LabTemplate, made.json()["id"]).archive_key.partition("/")
    assert _contents(build_context(get_storage().get(bucket, key))) == SITE  # stored whole after the check


def test_labs_on_another_machine_do_not_use_up_this_one(client, teacher, student, monkeypatch):
    """A running VM lab leaves the Docker host's memory alone."""
    from palestrix.api.instances import check_host_memory

    monkeypatch.setattr(DemoProvider, "lab_memory_gb", lambda self: 1000.0, raising=False)
    made = client.post("/api/v1/labs/templates", headers=teacher, data={
        "slug": f"vm-{uuid.uuid4().hex[:6]}:1.0", "title": "Machine", "kind": "vm", "vm_template": "x", "ram_gb": "14"})
    with SessionLocal() as db:
        db.add(Instance(id=f"lab-{uuid.uuid4().hex[:6]}", template_id=made.json()["id"], owner_id=db.query(User.id).first()[0],
                        tenant_id="test-tenant", state=InstanceState.running))
        db.flush()
        monkeypatch.setattr(get_settings(), "docker_reserved_ram_gb", 2.0)
        others = db.query(Instance).join(LabTemplate, LabTemplate.id == Instance.template_id).filter(
            LabTemplate.kind == "container", Instance.state == InstanceState.running)
        for row in others:
            row.state = InstanceState.expired
        check_host_memory(db, DockerProvider(runner=Cli()), LabTemplate(kind="container", ram_gb=14))
        db.rollback()
