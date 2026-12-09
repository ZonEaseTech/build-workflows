"""Copy only approved project outputs into the release."""
from pathlib import Path
import re
import shutil
import stat
import sys
import zipfile

project, source, destination = sys.argv[1:]
root = Path(source)
files = sorted(root.glob("*.zip"))
if not files or (project == "shiftmochi" and {p.name for p in files} != {"app-dist.zip", "deploy.zip"}):
    raise SystemExit("Incomplete release outputs")
GOT_THAT = {"web.zip": r"(main\.dart\.js|flutter_bootstrap\.js|index\.html)",
            "android.zip": r"gotthat-[0-9.]+(-test)?\.apk|gotthat-[0-9.]+-play\.aab",
            "ios.zip": r"gotthat-[0-9.]+-[0-9]+-(test|prod)\.ipa"}
# GotThat web builds also deliver deployment.zip: the whole site (landing, admin, web app, legal pages and the
# pre-built Worker) with its manifest, so the website no longer needs the self-hosted Mac.
GOT_THAT_DEPLOY = ["deployment.json", "worker/worker.js", "assets/index.html", "assets/app/main.dart.js", "assets/app/.source-commit"]
GOT_THAT_SETS = [{n} for n in GOT_THAT] + [{"web.zip", "deployment.zip"}]
if project == "got-that" and {p.name for p in root.iterdir()} not in GOT_THAT_SETS:
    raise SystemExit("Incomplete GotThat build")
if project == "ttpos-cli" and {p.name for p in root.iterdir()} != {"ttpos-cli.zip"}:
    raise SystemExit("Incomplete CLI build")
# TTPOS Lite: build.yml delivers a verification receipt; app.yml delivers the signed Android release bundle
# or the unsigned Windows test installer.
LITE_RECEIPT = [".source-commit", "checks.txt", "version.json"]
LITE_APK = r"dcc-pos-[0-9]+\.[0-9]+\.[0-9]+-[0-9]+-android-universal\.apk"
LITE_EXE = r"dcc-pos-[0-9]+\.[0-9]+\.[0-9]+-[0-9]+-windows-x64-setup\.exe"
if project == "ttpos-lite" and {p.name for p in root.iterdir()} not in ({"ttpos-lite-checks.zip"}, {"android-release.zip"}, {"windows-test.zip"}):
    raise SystemExit("Incomplete TTPOS Lite outputs")
CLI_PLATFORMS = ("linux-x64", "linux-arm64", "darwin-x64", "darwin-arm64")
CLI_REQUIRED = [".source-commit", "VERSION", "npm/cli/package.json", "bundle/README.md", "bundle/install.sh", "bundle/CHANGELOG.md"]
CLI_REQUIRED += [f"npm/cli-{p}/{f}" for p in CLI_PLATFORMS for f in ("package.json", "bin/ttpos")]
CATALOG = {".source-commit", "client/install.sh", "client/bindpub-catalog-data.mjs",
            "client/bindpub-catalog-data-client.mjs", "client/skill/SKILL.md",
            "client/skill/agents/openai.yaml"}
if project == "bindpub-catalog" and {p.name for p in root.iterdir()} != {"bindpub-catalog-data.zip"}:
    raise SystemExit("Unexpected consumer output")
if project == "bindpub-run" and {p.name for p in root.iterdir()} != {"web.zip"}:
    raise SystemExit("Unexpected Bind Pub Run output")
# Projects without rules of their own get the general checks; their ci-build.sh verifies the files they need.
OWN_RULES = {"skills", "shiftmochi", "got-that", "ttpos-cli", "ttpos-lite", "bindpub-catalog", "bindpub-run"}
SECRET = re.compile(r"(^|/)(\.env|\.dev\.vars)($|[./])|\.(pem|p8|p12|pfx|key|jks|keystore|mobileprovision)$", re.I)
if project not in OWN_RULES and {p.name for p in root.iterdir()} != {p.name for p in files}:
    raise SystemExit("Deliver zip files only")
for path in files:
    if path.is_symlink() or not path.is_file() or not re.fullmatch(r"[A-Za-z0-9._-]+\.zip", path.name):
        raise SystemExit("Invalid release output")
    with zipfile.ZipFile(path) as archive:
        if project == "bindpub-catalog":
            entries = archive.infolist()
            if (len(entries) != len(CATALOG) or set(archive.namelist()) != CATALOG
                    or any(not entry.file_size or stat.S_ISLNK(entry.external_attr >> 16) for entry in entries)):
                raise SystemExit("Unexpected consumer archive")
            if archive.read(".source-commit").decode().strip() != (root.parent / "sha").read_text().strip():
                raise SystemExit("Consumer revision mismatch")
        if project == "got-that" and path.name == "deployment.zip":
            names = archive.namelist()
            if (any(n not in names or not archive.getinfo(n).file_size for n in [".source-commit", *GOT_THAT_DEPLOY])
                    or archive.read(".source-commit").decode().strip() != (root.parent / "sha").read_text().strip()):
                raise SystemExit("Incomplete GotThat deployment")
            for name in names:
                if name.startswith("/") or ".." in name.split("/") or not (
                        name in (".source-commit", "deployment.json") or name.startswith(("assets/", "worker/"))):
                    raise SystemExit("Unexpected deployment entry")
                if re.search(r"(^|/)\.env($|\.)|\.dev\.vars$|\.(pem|p8|p12|key|jks)$", name):
                    raise SystemExit("Unexpected deployment entry")
        elif project == "got-that":
            names = archive.namelist()
            wanted = [n for n in names if re.fullmatch(GOT_THAT[path.name], n)]
            if not archive.getinfo(".source-commit").file_size or not wanted or any(not archive.getinfo(n).file_size for n in wanted):
                raise SystemExit("Incomplete GotThat archive")
            if path.name == "web.zip" and len(wanted) != 3:
                raise SystemExit("Incomplete web archive")
            if path.name != "web.zip" and (len(wanted) != 1 or set(names) - set(wanted) - {".source-commit", ".testflight-build"}):
                raise SystemExit("Unexpected app archive entry")
        if project == "ttpos-cli":
            names = archive.namelist()
            for name in CLI_REQUIRED:
                if not archive.getinfo(name).file_size:
                    raise SystemExit("Incomplete CLI archive")
            # Only compiled packages and public documents; never source code.
            for name in names:
                if name.startswith("/") or ".." in name.split("/") or not (
                    name in (".source-commit", "VERSION") or name.startswith(("npm/", "bundle/"))):
                    raise SystemExit("Unexpected CLI archive entry")
                if name.endswith(".go") or name.endswith((".env", ".pem", ".key")):
                    raise SystemExit("Unexpected CLI archive entry")
        if project == "ttpos-lite":
            names = archive.namelist()
            apks = [n for n in names if re.fullmatch(LITE_APK, n)]
            exes = [n for n in names if re.fullmatch(LITE_EXE, n)]
            wanted = {"ttpos-lite-checks.zip": LITE_RECEIPT, "android-release.zip": sorted([".source-commit", "update.json", *apks]),
                      "windows-test.zip": sorted([".source-commit", *exes])}[path.name]
            if (path.name == "android-release.zip" and len(apks) != 1) or (path.name == "windows-test.zip" and len(exes) != 1) \
                    or sorted(names) != wanted or any(not archive.getinfo(n).file_size for n in names):
                raise SystemExit("Unexpected TTPOS Lite archive")
        if project == "bindpub-run":
            names = archive.namelist()
            required = {".source-commit", "api/index.js", "api/wrangler.json", "dist/admin/index.html", "cli/cli.mjs"}
            if not required.issubset(names) or len(set(names)) != len(names):
                raise SystemExit("Incomplete Bind Pub Run archive")
            if archive.read(".source-commit").decode().strip() != (root.parent / "sha").read_text().strip():
                raise SystemExit("Bind Pub Run revision mismatch")
            for entry in archive.infolist():
                name = entry.filename
                if stat.S_ISLNK(entry.external_attr >> 16) or name.startswith("/") or ".." in name.split("/"):
                    raise SystemExit("Unexpected Bind Pub Run archive entry")
                # zip CLI emits parent directories; Python zipfile may omit them.
                if entry.is_dir() and name == "dist/":
                    continue
                if name != ".source-commit" and not name.startswith(("api/", "dist/admin/", "dist/app/", "site/", "cli/")):
                    raise SystemExit("Unexpected Bind Pub Run archive entry")
                if any(part.startswith(".env") or part.startswith(".dev.vars") for part in name.split("/")) or name.endswith((".pem", ".key")):
                    raise SystemExit("Unexpected Bind Pub Run secret file")
                if not entry.is_dir() and not entry.file_size:
                    raise SystemExit("Empty Bind Pub Run archive entry")
        if project not in OWN_RULES:
            names = archive.namelist()
            if len(set(names)) != len(names) or not any(entry.file_size for entry in archive.infolist()):
                raise SystemExit("Empty or ambiguous archive")
            for entry in archive.infolist():
                if stat.S_ISLNK(entry.external_attr >> 16) or entry.filename.startswith("/") or ".." in entry.filename.split("/"):
                    raise SystemExit("Unsafe archive entry")
                if SECRET.search(entry.filename):
                    raise SystemExit("Secret-like file in archive")
            if ".source-commit" in names and archive.read(".source-commit").decode().strip() != (root.parent / "sha").read_text().strip():
                raise SystemExit("Revision mismatch")
        if archive.testzip() is not None:
            raise SystemExit("Invalid zip content")
    shutil.copyfile(path, Path(destination) / path.name)
