# Libraries a draft can add

Some downloads leave out a small library the game's code needs. When the game asks for one of these and the source does not have it, a drafted Vita build includes the copy here.

| Library | Version | Licence | From |
|---|---|---|---|
| TinyXML | 2.6.2 | zlib (in each file's header) | `tinyxml_2.6.2.orig.tar.gz`, SHA-256 `15bdfdcec58a7da30adc87ac2b078e4417dbe5392f3afb719f9ba6d062645593` |

`tinyxmlparser.cpp` also has Debian's fixes for CVE-2021-42260 and CVE-2023-34194. Nothing else is changed except line endings.
