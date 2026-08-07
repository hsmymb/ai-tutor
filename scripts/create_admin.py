"""交互式创建管理员密码并写入 .env 文件。

用法: python scripts/create_admin.py
"""

from __future__ import annotations

import getpass
import sys
from pathlib import Path


def main() -> None:
    try:
        import bcrypt
    except ImportError:
        print("错误: 需要安装 bcrypt。运行: pip install bcrypt")
        sys.exit(1)

    print("=== AI智控 管理员密码设置 ===\n")

    username = input("管理员用户名 [admin]: ").strip() or "admin"
    password = getpass.getpass("管理员密码: ")
    if not password:
        print("错误: 密码不能为空")
        sys.exit(1)

    password2 = getpass.getpass("确认密码: ")
    if password != password2:
        print("错误: 两次密码不一致")
        sys.exit(1)

    # 生成 bcrypt hash
    password_hash = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")

    # 更新 .env 文件
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if not env_path.exists():
        print(f"\n未找到 .env 文件，正在从 .env.example 创建...")
        example_path = env_path.parent / ".env.example"
        if example_path.exists():
            env_path.write_text(example_path.read_text(encoding="utf-8"), encoding="utf-8")
        else:
            env_path.write_text("", encoding="utf-8")

    # 读取现有内容
    lines = env_path.read_text(encoding="utf-8").splitlines()
    new_lines: list[str] = []
    found_username = False
    found_hash = False

    for line in lines:
        if line.startswith("ADMIN_USERNAME="):
            new_lines.append(f"ADMIN_USERNAME={username}")
            found_username = True
        elif line.startswith("ADMIN_PASSWORD_HASH="):
            new_lines.append(f"ADMIN_PASSWORD_HASH={password_hash}")
            found_hash = True
        else:
            new_lines.append(line)

    if not found_username:
        new_lines.append(f"ADMIN_USERNAME={username}")
    if not found_hash:
        new_lines.append(f"ADMIN_PASSWORD_HASH={password_hash}")

    env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")

    print(f"\n✓ 管理员密码已写入 {env_path}")
    print(f"  用户名: {username}")
    print(f"  密码哈希: {password_hash[:20]}...")
    print("\n重启服务后生效。")


if __name__ == "__main__":
    main()
