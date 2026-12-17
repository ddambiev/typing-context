import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from typing_context.icon import create_app_image

path = Path(__file__).resolve().parent.parent / "assets" / "typing_context.ico"
path.parent.mkdir(parents=True, exist_ok=True)
create_app_image().save(path, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print(path)
