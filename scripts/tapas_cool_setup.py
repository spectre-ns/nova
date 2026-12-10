"""Collabora's configuration for the pod, written by tapas-start.sh before coolwsd starts.

    python tapas_cool_setup.py <installed coolwsd.xml> <coolwsd.xml to write> <WOPI host, e.g. http://127.0.0.1:8200>

From the installed file, with three lists narrowed (the rest is set on coolwsd's command line):
  * the WOPI hosts: only Nova (``alias_groups`` in mode ``groups``), not "the first host to connect";
  * who may call the REST endpoints (conversion): only 127.0.0.1 and ::1, and they are not also data sources;
  * the hosts a document may fetch from (``lok_allow``): none of its own (the WOPI host stays allowed by coolwsd);
and one list added: ``restricted_commands``, the commands Collabora refuses to a user its WOPI CheckFileInfo calls
restricted (``IsUserRestricted``, ``nova/integrations/wopi.py``, every user). A comment is always on the record in Nova,
so the commands that add, change, answer, resolve or delete a comment in a document are among them (the comments already
in a file are still shown).
"""

from __future__ import annotations

import sys
import xml.etree.ElementTree as ET

# Collabora's own comment commands that write: the commenting UI of a document is not offered
NO_COMMENTS = (".uno:InsertAnnotation", ".uno:InsertThreadedComment", ".uno:EditAnnotation", ".uno:ReplyComment",
               ".uno:ReplyToAnnotation", ".uno:ResolveComment", ".uno:ResolveCommentThread", ".uno:DeleteAnnotation",
               ".uno:DeleteComment", ".uno:DeleteCommentThread", ".uno:DeleteAllAnnotation", ".uno:PromoteComment")


def main(src: str, dst: str, wopi_host: str) -> None:
    tree = ET.parse(src)
    root = tree.getroot()
    net = root.find("net")
    post = net.find("post_allow")
    for h in list(post.findall("host")):
        post.remove(h)
    post.set("allow", "false")
    for cidr in ("127.0.0.1/32", "::1/128"):
        ET.SubElement(post, "host").text = cidr
    lok = net.find("lok_allow")
    for h in list(lok.findall("host")):
        lok.remove(h)
    groups = root.find("storage/wopi/alias_groups")
    for g in list(groups.findall("group")):
        groups.remove(g)
    groups.set("mode", "groups")
    host = ET.SubElement(ET.SubElement(groups, "group"), "host")
    host.set("allow", "true")
    host.text = wopi_host
    for old in root.findall("restricted_commands"):
        root.remove(old)
    ET.SubElement(root, "restricted_commands").text = " ".join(NO_COMMENTS)
    tree.write(dst, encoding="utf-8", xml_declaration=True)


if __name__ == "__main__":
    main(*sys.argv[1:4])
