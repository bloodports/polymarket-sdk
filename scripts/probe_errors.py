"""Retain the first failed tests across very verbose instrumented runs."""
from collections import deque


def excerpt(lines, probe):
    # Blood prints each name on the line before its verdict. Omit successful
    # pairs so late failures remain visible even after thousands of cases.
    header, failures, tail = [], [], deque(maxlen=6)
    previous = b""
    context = 0
    for line in lines:
        if probe.search(line):
            continue
        if len(header) < 8:
            header.append(line)
        if line.lstrip().startswith((b"fail ", b"refused ", b"blood trap:", b"blood failure:",
                                     b"error:", b"rerun:")):
            if not context and len(failures) < 60:
                failures.append(previous)
            context = 5
        if context:
            if len(failures) < 60:
                failures.append(line)
            context -= 1
        tail.append(line)
        previous = line
    body = b"".join(failures or header)[:8000]
    return (body + b"\n" + b"".join(tail)[-1800:]).decode(errors="replace").strip()
