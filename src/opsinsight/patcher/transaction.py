import os
import shutil
import stat
import time
import uuid
from typing import List, Dict, Any, Optional


def ensure_gitignore_entries(workspace_dir: str = ".") -> bool:
    """
    Safeguards .gitignore by ensuring `.opsinsight/` and `.ops.config`
    are present without duplicating existing entries.
    Returns True if any new entry was added, False otherwise.
    """
    gitignore_path = os.path.join(workspace_dir, ".gitignore")
    entries_to_ensure = [".opsinsight/", ".ops.config"]
    existing_lines: List[str] = []

    if os.path.exists(gitignore_path):
        try:
            with open(gitignore_path, "r", encoding="utf-8") as f:
                existing_lines = [line.strip() for line in f.read().splitlines()]
        except Exception:
            existing_lines = []

    added = False
    new_lines = []
    for entry in entries_to_ensure:
        norm_entry = entry.rstrip("/")
        # Check if present either as entry or entry/
        present = any(
            line == entry or line == norm_entry or line == f"{norm_entry}/"
            for line in existing_lines
        )
        if not present:
            new_lines.append(entry)
            added = True

    if added:
        try:
            with open(gitignore_path, "a", encoding="utf-8") as f:
                # Add newline prefix if file does not end with newline
                if os.path.exists(gitignore_path) and os.path.getsize(gitignore_path) > 0:
                    with open(gitignore_path, "rb") as rf:
                        rf.seek(-1, os.SEEK_END)
                        last_byte = rf.read(1)
                    if last_byte != b"\n":
                        f.write("\n")
                for entry in new_lines:
                    f.write(f"{entry}\n")
        except Exception:
            pass

    return added


class PatchTransaction:
    """
    Context manager providing atomic snapshot, verification, and byte-level rollback
    for modified files.
    - Snapshot: Captures exact pre-patch bytes and file permissions (stat().st_mode) in memory
      AND writes backup copies to .opsinsight/backups/<session_id>/.
    - .gitignore Safeguard: Automatically ensures .opsinsight/ and .ops.config are safely
      present in .gitignore.
    - Transactional Rollback: Restores all modified files to exact pre-patch bytes and permissions
      atomically on failure or unhandled exception.
    - Cleanup: On .commit(), removes the temporary session backup directory.
    """

    def __init__(
        self,
        target_files: List[str],
        session_id: Optional[str] = None,
        workspace_dir: Optional[str] = None,
        backup_root: Optional[str] = None
    ) -> None:
        self.workspace_dir = os.path.abspath(workspace_dir or os.getcwd())
        self.target_files = [os.path.abspath(f) for f in target_files]
        self.session_id = session_id or f"session_{int(time.time() * 1000)}_{uuid.uuid4().hex[:8]}"
        self.backup_root = os.path.abspath(backup_root or os.path.join(self.workspace_dir, ".opsinsight", "backups"))
        self.session_backup_dir = os.path.join(self.backup_root, self.session_id)

        self._snapshots: Dict[str, Dict[str, Any]] = {}
        self._committed: bool = False
        self._rolled_back: bool = False

    def __enter__(self) -> "PatchTransaction":
        # 1. Ensure .gitignore safeguard
        ensure_gitignore_entries(self.workspace_dir)

        # 2. Create session backup directory
        os.makedirs(self.session_backup_dir, exist_ok=True)

        # 3. Capture snapshots (in memory AND on disk)
        for idx, file_path in enumerate(self.target_files):
            if os.path.exists(file_path):
                with open(file_path, "rb") as f:
                    file_bytes = f.read()
                file_mode = os.stat(file_path).st_mode

                # Snapshot in memory
                self._snapshots[file_path] = {
                    "existed": True,
                    "bytes": file_bytes,
                    "mode": file_mode
                }

                # Backup copy on disk
                base_name = os.path.basename(file_path)
                backup_file_name = f"{idx}_{base_name}.bak"
                backup_file_path = os.path.join(self.session_backup_dir, backup_file_name)
                with open(backup_file_path, "wb") as bf:
                    bf.write(file_bytes)
                os.chmod(backup_file_path, file_mode)
            else:
                self._snapshots[file_path] = {
                    "existed": False,
                    "bytes": None,
                    "mode": None
                }

        return self

    def rollback(self) -> None:
        """
        Atomically restores all target files to exact pre-patch bytes and permissions.
        Removes any newly created files that did not exist before the snapshot.
        """
        if self._rolled_back:
            return

        for file_path, snapshot in self._snapshots.items():
            if snapshot["existed"]:
                parent = os.path.dirname(file_path)
                if parent and not os.path.exists(parent):
                    os.makedirs(parent, exist_ok=True)

                with open(file_path, "wb") as f:
                    f.write(snapshot["bytes"])
                if snapshot["mode"] is not None:
                    os.chmod(file_path, snapshot["mode"])
            else:
                # File was newly created during the transaction; delete it
                if os.path.exists(file_path):
                    try:
                        os.remove(file_path)
                    except OSError:
                        pass

        # Cleanup backup directory on rollback as well
        if os.path.exists(self.session_backup_dir):
            shutil.rmtree(self.session_backup_dir, ignore_errors=True)

        self._rolled_back = True

    def commit(self) -> None:
        """
        Marks transaction as successfully verified and removes temporary session backup files.
        """
        self._committed = True
        if os.path.exists(self.session_backup_dir):
            shutil.rmtree(self.session_backup_dir, ignore_errors=True)

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        # If an unhandled exception occurred or the transaction was never committed, rollback
        if exc_type is not None or not self._committed:
            self.rollback()
