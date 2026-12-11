# Missing drive board ROMs (Supermodel force feedback)

**Status, 11 Dec 2026: done.** All five zips now hold their drive ROM with the right checksum, and each game loads in
Supermodel without warnings.


Supermodel runs a game's drive board, and so gives force feedback, only when the drive board's ROM is **inside that
game's zip**. Five of your sets don't have theirs, but you already own both files, in other zips:

| Game | Zip | Needs | Size | CRC32 | You already have it in |
| --- | --- | --- | --- | --- | --- |
| Indy 500 | `ROMs\model2\indy500.zip` | `epr-18261.ic9` | 64 KB | `0C7FAC58` | `stcc.zip` |
| Over Rev | `ROMs\model2\overrev.zip` | `epr-18261.ic9` | 64 KB | `0C7FAC58` | `stcc.zip` |
| Le Mans 24 | `ROMs\model3\lemans24.zip` | `epr-18261.ic9` | 64 KB | `0C7FAC58` | `model2\stcc.zip` |
| Scud Race | `ROMs\model3\scud.zip` | `epr-19338a.bin` | 64 KB | `C9FAC464` | `dirtdvls.zip` |
| Emergency Call Ambulance | `ROMs\model3\eca.zip` | `epr-19338a.bin` | 64 KB | `C9FAC464` | `dirtdvls.zip` |

These boards really do share a program. Supermodel's own notes say EPR-18261 is the program of Le Mans 24's board,
used by Indy 500, Touring Car and Over Rev. Scud Race, ECA and Dirt Devils use EPR-19338A.

## To fix it

Copy each file into the zips that need it, with the same name. Keep a backup of the zips first. A ROM manager can
also do it, but it may rename or rebuild your sets.

```powershell
Add-Type -AssemblyName System.IO.Compression.FileSystem
function Copy-RomBetweenZips($from, $file, $to) {
  $src = [IO.Compression.ZipFile]::OpenRead($from)
  $dst = [IO.Compression.ZipFile]::Open($to, 'Update')
  try {
    if (-not $dst.GetEntry($file)) {
      $in = $src.GetEntry($file).Open(); $out = $dst.CreateEntry($file).Open()
      $in.CopyTo($out); $out.Dispose(); $in.Dispose()
    }
  } finally { $src.Dispose(); $dst.Dispose() }
}
$m2 = 'ROMs\model2'; $m3 = 'ROMs\model3'
Copy-RomBetweenZips "$m2\stcc.zip"     'epr-18261.ic9'  "$m2\indy500.zip"
Copy-RomBetweenZips "$m2\stcc.zip"     'epr-18261.ic9'  "$m2\overrev.zip"
Copy-RomBetweenZips "$m2\stcc.zip"     'epr-18261.ic9'  "$m3\lemans24.zip"
Copy-RomBetweenZips "$m3\dirtdvls.zip" 'epr-19338a.bin' "$m3\scud.zip"
Copy-RomBetweenZips "$m3\dirtdvls.zip" 'epr-19338a.bin' "$m3\eca.zip"
```

The other sets already have theirs: Daytona USA, Sega Rally, Touring Car, Daytona USA 2 Power Edition, Sega Rally 2,
Scud Race Plus and Dirt Devils.
