"""出題モード：高橋の AI家庭教師(リポジトリ直下の tutor パッケージ)の TeacherEngine を Web から使う。

tutor パッケージは標準ライブラリだけで書かれていて、backend とは別に CLI(python3 -m tutor)でも動く。
backend からは import できるよう、リポジトリの直下を import パスに足しておく。
"""

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[4]
if str(_REPO_ROOT) not in sys.path:
    sys.path.append(str(_REPO_ROOT))
