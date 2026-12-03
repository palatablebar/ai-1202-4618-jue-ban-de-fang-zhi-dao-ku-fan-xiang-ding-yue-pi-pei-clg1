"""通过 `python3 -m bookwatch` 触发绝版地方志到库反向订阅匹配命令行入口。"""

from __future__ import annotations

import sys
from typing import Optional, Sequence

from bookwatch.cli import run_bkw_cli


def invoke_bkw_entrypoint(argv: Optional[Sequence[str]] = None) -> int:
    """包装 CLI 执行入口并规范化退出码。"""
    args = list(argv) if argv is not None else sys.argv[1:]
    try:
        code = run_bkw_cli(args)
    except KeyboardInterrupt:
        return 130
    return int(code)


def main() -> None:
    """标准模块脚本主函数。"""
    status_code = invoke_bkw_entrypoint()
    if status_code != 0:
        raise SystemExit(status_code)


if __name__ == "__main__":
    main()
