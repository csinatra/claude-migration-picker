"""Inspect explicitly selected Skill packages as inert data. No extraction or execution."""

from dataclasses import dataclass
import io
from pathlib import Path, PurePosixPath
import re
import stat
from zipfile import ZipFile, ZIP_DEFLATED


MIB = 1024 * 1024
MAX_SKILL = 20 * MIB
MAX_SKILL_BATCH = 64 * MIB
MAX_SKILLS = 100
MAX_FILES = 100
MAC_METADATA = {"__MACOSX", ".DS_Store"}
TEXT = {".md", ".markdown", ".txt"}


@dataclass(frozen=True)
class Skill:
    filename: str
    name: str
    description: str
    text: str
    files: tuple
    suffix: str
    data: bytes
    unpacked: int

    @property
    def stem(self):
        return self.name

    @property
    def extra_formats(self):
        return any(PurePosixPath(name).suffix.lower() not in TEXT for name in self.files)


def safe_parts(value):
    parts = value.rstrip("/").split("/")
    if (len(parts) > 24 or len(value) > 1024
            or any(not part or part in {".", ".."} or part.rstrip(" .") != part
                   or len(part) > 180 or any(ord(char) < 32 for char in part) for part in parts)
            or set(value) & set('\\:<>|?*"')
            or any(re.fullmatch(r"(?i)(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])",
                                part.split(".")[0].rstrip(" ")) for part in parts)):
        raise ValueError("Archive contains unsafe or duplicate paths.")
    return parts


def archive_members(archive, limit, max_files):
    infos = archive.infolist()
    if len(infos) > max_files * 3:
        raise ValueError("Archive contains too many entries.")
    seen = set()
    ancestors = set()
    entries = []
    total = 0
    for item in infos:
        parts = safe_parts(item.orig_filename)
        if any(part in MAC_METADATA or part.startswith("._") for part in parts):
            continue
        if item.is_dir():
            continue
        key = "/".join(parts).casefold()
        prefixes = {"/".join(parts[:i]).casefold() for i in range(1, len(parts))}
        kind = stat.S_IFMT(item.external_attr >> 16)
        if key in seen or key in ancestors or prefixes & seen or kind not in {0, stat.S_IFREG}:
            raise ValueError("Archive contains unsafe or duplicate paths.")
        if item.flag_bits & 1:
            raise ValueError("Encrypted source archives are not supported.")
        seen.add(key)
        ancestors.update(prefixes)
        entries.append(item)
        total += item.file_size
        if len(entries) > max_files or total > limit:
            raise ValueError("Archive exceeds the file-count or unpacked size limit.")
    return entries


def read_member(archive, member, limit):
    if member.file_size > limit:
        raise ValueError("Archive member exceeds the size limit.")
    with archive.open(member) as stream:
        data = stream.read(limit + 1)
    if len(data) > limit or len(data) != member.file_size:
        raise ValueError("Archive member size does not match its header.")
    return data


def metadata(contents):
    text = contents.decode("utf-8-sig")
    lines = text.splitlines()
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        raise ValueError("SKILL.md needs frontmatter with a name and description.")
    fields = {}
    for line in lines[1:lines.index("---", 1)]:
        m = re.fullmatch(r"(name|description):\s*(.*?)\s*", line)
        if m:
            key, value = m.groups()
            if key in fields:
                raise ValueError("SKILL.md has repeated metadata.")
            if value and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            fields[key] = value
    name = fields.get("name", "")
    description = fields.get("description", "")
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name) or len(name) > 64:
        raise ValueError("SKILL.md needs a valid lowercase, hyphenated name.")
    if not description or len(description) > 1024 or description in {"|", ">", "|-", ">-"}:
        raise ValueError("SKILL.md needs a one-line description of up to 1024 characters.")
    return name, description, text


def pack_skill(filename, files, convert_flat=False):
    roots = [name for name in files if PurePosixPath(name).name == "SKILL.md"]
    if len(roots) != 1:
        raise ValueError("Each Skill needs exactly one SKILL.md.")
    root = roots[0]
    prefix = root[:-len("SKILL.md")]
    if any(not name.startswith(prefix) for name in files):
        raise ValueError("A Skill contains files outside its folder.")
    name, description, text = metadata(files[root])
    relative = {path[len(prefix):]: data for path, data in files.items()}
    if len(files) == 1 and convert_flat:
        return Skill(filename, name, description, text, ("SKILL.md",), ".md", files[root], len(files[root]))
    output = io.BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        for path, data in relative.items():
            archive.writestr(path, data)
    return Skill(filename, name, description, text, tuple(relative), ".zip", output.getvalue(),
                 sum(map(len, relative.values())))


def skill_archive(filename, data):
    if len(data) > MAX_SKILL_BATCH:
        raise ValueError("Skills archive exceeds 64 MiB.")
    with ZipFile(io.BytesIO(data)) as archive:
        members = archive_members(archive, MAX_SKILL_BATCH, MAX_FILES * 3)
        roots = [e for e in members if PurePosixPath(e.filename).name == "SKILL.md"]
        if len(roots) == 1:
            if len(members) > MAX_FILES or sum(e.file_size for e in members) > MAX_SKILL:
                raise ValueError("One Skill may contain at most 100 files and 20 MiB.")
            return [pack_skill(filename, {e.filename: read_member(archive, e, MAX_SKILL) for e in members})]
        if roots and all("/" in e.filename for e in roots):
            folders = {}
            for entry in members:
                folder, _, name = entry.filename.partition("/")
                if not name:
                    raise ValueError("Keep each Skill in its own folder, without loose files.")
                folders.setdefault(folder, []).append(entry)
            result = []
            if len(folders) > MAX_SKILLS:
                raise ValueError("Too many Skills in this archive.")
            for folder, entries in folders.items():
                if len(entries) > MAX_FILES or sum(e.file_size for e in entries) > MAX_SKILL:
                    raise ValueError("One Skill may contain at most 100 files and 20 MiB.")
                result.append(pack_skill(folder + ".zip", {
                    e.filename: read_member(archive, e, MAX_SKILL) for e in entries}))
            return result
        if (not roots and members and len(members) <= MAX_SKILLS
                and all(PurePosixPath(e.filename).suffix.lower() in {".skill", ".zip", ".md"}
                        for e in members)):
            result = []
            total = 0
            for entry in members:
                part = read_member(archive, entry, MAX_SKILL)
                base = PurePosixPath(entry.filename).name
                if PurePosixPath(base).suffix.lower() == ".md":
                    skill = pack_skill(base, {"SKILL.md": part}, convert_flat=True)
                else:
                    with ZipFile(io.BytesIO(part)) as inner:
                        leaves = archive_members(inner, MAX_SKILL, MAX_FILES)
                        size = sum(leaf.file_size for leaf in leaves)
                        if total + size > MAX_SKILL_BATCH:
                            raise ValueError("Skills batch exceeds 64 MiB unpacked.")
                        skill = pack_skill(base, {leaf.filename: read_member(inner, leaf, MAX_SKILL)
                                                   for leaf in leaves})
                total += skill.unpacked
                if total > MAX_SKILL_BATCH:
                    raise ValueError("Skills batch exceeds 64 MiB unpacked.")
                result.append(skill)
            return result
    raise ValueError("No Skill packages found. Choose a .skill file, Skill ZIP, or Skill Markdown.")


def skill_folder(path):
    if path.is_symlink() or not (path / "SKILL.md").is_file():
        raise ValueError("A Skill folder must contain SKILL.md.")
    files = {}
    seen = set()
    total = 0
    for file in sorted(path.rglob("*")):
        if file.is_symlink():
            raise ValueError("A Skill folder must not contain symlinks.")
        if file.is_dir():
            continue
        name = file.relative_to(path).as_posix()
        parts = safe_parts(name)
        if any(part in MAC_METADATA or part.startswith("._") for part in parts):
            continue
        if not file.is_file() or file.stat().st_size > MAX_SKILL - total or len(files) >= MAX_FILES:
            raise ValueError("Skill folder exceeds its file or size limit.")
        if name.casefold() in seen:
            raise ValueError("Skill folder contains duplicate paths.")
        with file.open("rb") as stream:
            data = stream.read(MAX_SKILL - total + 1)
        total += len(data)
        if total > MAX_SKILL:
            raise ValueError("Skill folder exceeds 20 MiB.")
        files[name] = data
        seen.add(name.casefold())
    return pack_skill(path.name + ".zip", files)


def load_skills(paths):
    result = []
    total = 0
    for path in paths:
        if path.is_dir() and not path.is_symlink():
            if (path / "SKILL.md").is_file():
                batch = [skill_folder(path)]
            else:
                children = [p for p in path.iterdir() if not p.name.startswith(".") and
                            (p.is_dir() and (p / "SKILL.md").is_file() or
                             p.is_file() and p.suffix.lower() in {".md", ".zip", ".skill"})]
                if not children or len(children) > MAX_SKILLS:
                    raise ValueError("Choose a folder of at most 100 Skill packages.")
                batch = load_skills(sorted(children))
        else:
            if path.is_symlink() or not path.is_file() or path.suffix.lower() not in {".md", ".zip", ".skill"}:
                raise ValueError("Choose a .skill, .zip, .md, or Skill folder.")
            limit = MAX_SKILL if path.suffix.lower() in {".md", ".skill"} else MAX_SKILL_BATCH
            if path.stat().st_size > limit:
                raise ValueError("Selected Skill file exceeds its size limit.")
            with path.open("rb") as stream:
                payload = stream.read(limit + 1)
            if len(payload) > limit:
                raise ValueError("Selected Skill file exceeds its size limit.")
            batch = ([pack_skill(path.name, {"SKILL.md": payload}, convert_flat=True)]
                     if path.suffix.lower() == ".md" else skill_archive(path.name, payload))
        total += sum(item.unpacked for item in batch)
        result.extend(batch)
        if len(result) > MAX_SKILLS or total > MAX_SKILL_BATCH:
            raise ValueError("A Skills batch is limited to 100 Skills and 64 MiB unpacked.")
    return result
