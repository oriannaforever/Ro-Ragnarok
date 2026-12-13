"""Build step only. Do not run on requests. Fixed upstream origin, paths and hashes."""

from hashlib import sha256
import io
from pathlib import Path
import tarfile
import tempfile
from urllib.request import urlopen

from integrity import UPSTREAM, UPSTREAM_SHA, verify


def prepare():
    if UPSTREAM.exists():
        return verify()
    expected = {row[66:]:row[:64] for row in Path("native.sha256").read_text().splitlines()}
    url = "https://codeload.github.com/z2911902/ROItemSearchApp/tar.gz/" + UPSTREAM_SHA
    with urlopen(url, timeout=35) as stream:
        if stream.geturl() != url:
            raise RuntimeError("Unexpected origin")
        archive = stream.read(16000001)
    if len(archive) > 16000000:
        raise ValueError("Archive size limit")
    with (
        tempfile.TemporaryDirectory(dir=UPSTREAM.parent) as temp,
        tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar,
    ):
        root = Path(temp) / "runtime"
        for name, digest in expected.items():
            if Path(name).is_absolute() or ".." in Path(name).parts:
                raise ValueError("Invalid path")
            entry = tar.getmember("ROItemSearchApp-" + UPSTREAM_SHA + "/" + name)
            if not entry.isfile() or entry.size > 40000000:
                raise ValueError("Unexpected member")
            data = tar.extractfile(entry).read()
            if sha256(data).hexdigest() != digest:
                raise ValueError("Checksum mismatch: " + name)
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            target.chmod(0o444)
        verify(root)
        root.rename(UPSTREAM)
    return verify()


if __name__ == "__main__":
    print("Verified private runtime", prepare())
