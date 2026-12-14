
import re
from rich.console import Console

from ..utils.get_content_hash import get_content_hash

console = Console()


def slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")


def chunk_document(file_path: str, content: str) -> list[dict]:
   chunks = []

   current_title = None
   current_level = None
   current_lines = []
   current_section_id = None
   pending_anchor = None

   used_ids = set()

   for line in content.splitlines():
      match = re.match(r"^(={2,6})\s+(.+)$", line)
      anchor_match = re.match(
         r"^\[\[([^,\]]+)(?:,[^\]]*)?\]\]$",
         line.strip()
      )

      if anchor_match:
         pending_anchor = anchor_match.group(1).strip()
         continue

      if match:
         if current_title is not None:

            content = "\n".join(current_lines).strip()

            chunks.append({
               "file_path": file_path,
               "title": current_title,
               "level": current_level,
               "content": content,
               "section_id": current_section_id,
               "content_hash": get_content_hash(content)
            })

         current_level = len(match.group(1))
         current_title = match.group(2).strip()
         current_lines = []
         identifier = pending_anchor or slug(current_title)
         base_id = f"{file_path}#{identifier}"

         current_section_id = base_id
         counter = 2

         while current_section_id in used_ids:
            current_section_id = f"{base_id}-{counter}"
            counter += 1

         used_ids.add(current_section_id)

         pending_anchor = None

      else:
         if current_title is not None:
               current_lines.append(line)

         if line.strip():
               pending_anchor = None

   if current_title is not None:
      content = "\n".join(current_lines).strip()

      chunks.append({
         "file_path": file_path,
         "title": current_title,
         "level": current_level,
         "content": content,
         "section_id": current_section_id,
         "content_hash": get_content_hash(content)
      })

   return chunks
