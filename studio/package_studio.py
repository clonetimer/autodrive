"""Build single-root online-install product ZIP, exclude runtime/cache."""
import argparse,zipfile,hashlib
from pathlib import Path
from comparison import *
def main():
    p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    check_models(a.root/"models");check_comparison_models(a.root/"models");a.output.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(a.output,"w",zipfile.ZIP_DEFLATED) as z:
        for f in sorted(a.root.rglob("*")):
            rel=f.relative_to(a.root)
            if f.is_file() and not f.is_symlink() and not any(x in (".venv","__pycache__",".git") for x in rel.parts):
                z.write(f,"AutoDrive_R1_Studio/"+rel.as_posix())
    with zipfile.ZipFile(a.output) as z:require(z.testzip() is None,"package CRC failure")
    a.output.with_suffix(".zip.sha256").write_text(sha(a.output)+"  "+a.output.name+"\n")
if __name__=="__main__":main()
