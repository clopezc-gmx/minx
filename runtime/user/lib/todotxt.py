#!/usr/bin/env python3
"""Edit all open tasks in one text file.

  [ ] 1 primary: Summary     change the summary or list name to edit or move
  [x] 1 primary: Summary     complete
  [d] 1 primary: Summary     delete
  [ ] primary: New task      no number = new task
Removed lines are left unchanged.
"""

import os, re, shlex, subprocess, sys, tempfile, uuid
from datetime import datetime, timezone
from pathlib import Path
from icalendar import Calendar, Todo

ROOT = Path(os.environ.get("TASKS_DIR", "~/.tasks")).expanduser()
LINE = re.compile(r"^\[([ xXdD])\]\s+(?:(\d+)\s+)?([^:]+):\s*(.+)$")
SYNC = ["vdirsyncer", "sync", "nextcloud_tasks"]


def load():
    tasks = []
    for path in sorted(ROOT.glob("*/*.ics")):
        cal = Calendar.from_ical(path.read_bytes())
        for todo in cal.walk("VTODO"):
            if str(todo.get("STATUS", "")) not in ("COMPLETED", "CANCELLED"):
                tasks.append((path, cal, todo))
                break
    return tasks


def put(comp, key, value):
    comp.pop(key, None)
    comp.add(key, value)


def default_list(lists):
    """Use default_list from the todoman config, else the first list."""
    cfg = Path("~/.config/todoman/config.py").expanduser()
    text = cfg.read_text() if cfg.exists() else ""
    m = re.search(r"""^\s*default_list\s*=\s*["'](.+?)["']""", text, re.M)
    return m[1] if m and m[1] in lists else lists[0]


def edit(name, lists):
    """Open the file; in vim or nvim, give each list name its own color."""
    cmd = shlex.split(os.environ.get("EDITOR", "vim"))
    if os.path.basename(cmd[0]) not in ("vi", "vim", "nvim"):
        subprocess.run(cmd + [name], check=True)
        return
    colors = ["Green", "Cyan", "Yellow", "Magenta", "Blue", "Red"]
    rules = ["syntax on"]
    for i, lst in enumerate(lists):
        color = colors[i % len(colors)]
        rules.append(f"syntax match TaskList{i} /\\v^\\[.\\] +(\\d+ +)?\\zs\\V{lst}:/")
        rules.append(
            f"highlight TaskList{i} ctermfg={color} guifg={color} cterm=bold gui=bold"
        )
    # Ctrl-Space toggles [x]; most terminals send it as <Nul>
    rules += [
        "function! TaskToggle()",
        r"  if getline('.') =~# '^\[[ xXdD]\]'",
        r"    let mark = getline('.') =~? '^\[x\]' ? '[ ]' : '[x]'",
        "    call setline('.', mark . strpart(getline('.'), 3))",
        "  endif",
        "endfunction",
    ]
    for key in ("<Nul>", "<C-Space>"):
        rules += [
            f"nnoremap <buffer> <silent> {key} :call TaskToggle()<CR>",
            f"xnoremap <buffer> <silent> {key} :call TaskToggle()<CR>",
            f"inoremap <buffer> <silent> {key} <C-o>:call TaskToggle()<CR>",
        ]
    # Ctrl-N adds a task, Ctrl-D marks or unmarks deletion
    rules += [
        "function! TaskNew()",
        f"  call append(line('$'), '[ ] {default_list(lists)}: ')",
        "  call cursor(line('$'), 1)",
        "  startinsert!",
        "endfunction",
        "function! TaskDelete()",
        r"  if getline('.') =~# '^\[[ xXdD]\]'",
        r"    let mark = getline('.') =~? '^\[d\]' ? '[ ]' : '[d]'",
        "    call setline('.', mark . strpart(getline('.'), 3))",
        "  endif",
        "endfunction",
        "nnoremap <buffer> <silent> <C-n> :call TaskNew()<CR>",
        "nnoremap <buffer> <silent> <C-d> :call TaskDelete()<CR>",
        "xnoremap <buffer> <silent> <C-d> :call TaskDelete()<CR>",
    ]
    with tempfile.NamedTemporaryFile("w", suffix=".vim") as f:
        f.write("\n".join(rules) + "\n")
        f.flush()
        subprocess.run(cmd + ["-S", f.name, name], check=True)


def main():
    subprocess.run(SYNC, check=True)
    lists = sorted(p.name for p in ROOT.iterdir() if p.is_dir())
    tasks = load()
    old = {
        i: (p.parent.name, " ".join(str(t.get("SUMMARY", "")).split()))
        for i, (p, c, t) in enumerate(tasks, 1)
    }

    fd, name = tempfile.mkstemp(suffix=".txt", prefix="tasks-")
    with os.fdopen(fd, "w") as f:
        f.write(
            f"# Lists: {', '.join(lists)}\n# [x] = done, [d] = delete, no number = new\n"
        )
        for i, (lst, summary) in old.items():
            f.write(f"[ ] {i} {lst}: {summary}\n")
    edit(name, lists)

    # check every line before changing anything
    changes, seen = [], set()
    for line in Path(name).read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or re.match(r"^\[ \]\s+[^:]+:$", line):
            continue
        m = LINE.match(line)
        num = int(m[2]) if m and m[2] else None
        if (
            not m
            or m[3].strip() not in lists
            or (num is not None and (num not in old or num in seen))
        ):
            sys.exit(f"Bad line: {line}\nNothing changed. Your edits are in {name}")
        seen.add(num) if num else None
        changes.append((m[1].lower(), num, m[3].strip(), m[4].strip()))

    now = datetime.now(timezone.utc).replace(microsecond=0)
    for mark, num, lst, summary in changes:
        done = mark == "x"
        if mark == "d":
            if num is not None:
                tasks[num - 1][0].unlink()
                print(f"deleted: {old[num][0]}: {old[num][1]}")
            continue
        if num is None:
            cal, todo = Calendar(), Todo()
            cal.add("VERSION", "2.0")
            cal.add("PRODID", "-//todotxt//EN")
            uid = str(uuid.uuid4())
            todo.add("UID", uid)
            todo.add("DTSTAMP", now)
            todo.add("CREATED", now)
            todo.add("SUMMARY", summary)
            cal.add_component(todo)
            path = ROOT / lst / f"{uid}.ics"
        else:
            path, cal, todo = tasks[num - 1]
            if mark == " " and (lst, summary) == old[num]:
                continue
            if summary != old[num][1]:
                put(todo, "SUMMARY", summary)
        if done:
            if "RRULE" in todo:
                print(f"Skipped completing recurring task: {summary}")
            else:
                put(todo, "STATUS", "COMPLETED")
                put(todo, "COMPLETED", now)
                put(todo, "PERCENT-COMPLETE", 100)
        put(todo, "LAST-MODIFIED", now)
        target = ROOT / lst / path.name
        target.write_bytes(cal.to_ical())
        if target != path and path.exists():
            path.unlink()
        print(f"{'done' if done else 'saved'}: {lst}: {summary}")

    os.unlink(name)
    subprocess.run(SYNC, check=True)


if __name__ == "__main__":
    main()
