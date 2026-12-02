"""教域运维：默认只读预览过期考试；--apply 封卷，不调用模型。

python backend/scripts/close_expired_attempts.py --database-url sqlite:///副本.db
"""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import make_engine
from app.services.teaching.exam_mode import close_expired


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", default=get_settings().resolved_database_url())
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    engine = make_engine(args.database_url)
    try:
        with Session(engine) as session:
            print(json.dumps(close_expired(session, apply=args.apply), ensure_ascii=False, indent=2))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
