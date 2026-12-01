# Componentes de terceros

EagleFox 3 se distribuye bajo GPL v3 (ver `LICENSE`). El `.deb` del release incluye
emuladores (cores de libretro) y otros componentes de terceros, cada uno con su propia
licencia. Cada uno conserva su licencia y sus derechos de autor originales.

## Cores de libretro (`retro_cores/`)

Algunos cores tienen licencia de **uso no comercial**. Se redistribuyen aquí de forma
gratuita. **Si vas a vender o incluir EagleFox en un producto de pago, debes quitar los
cores marcados como "No comercial".**

| Core | Licencia (verificar en el repo oficial) |
|---|---|
| bsnes | GPL v3 |
| fbalpha2012 | No comercial (FinalBurn Alpha) |
| fbneo | No comercial (FinalBurn Neo) |
| fceumm | GPL v2 |
| genesis_plus_gx_wide | No comercial (licencia propia de Genesis Plus GX) |
| geolith | BSD-3-Clause |
| mame2000 | No comercial (licencia MAME) |
| mame2003 | No comercial (licencia MAME) |
| mame2003_midway | No comercial (licencia MAME) |
| mame2003_plus | No comercial (licencia MAME) |
| mame2010 | No comercial (licencia MAME) |
| mednafen_psx | GPL v2 |
| mednafen_psx_hw | GPL v2 |
| mednafen_supafaust | GPL v2 |
| nestopia | GPL v2 |
| pcee2 | Por verificar |
| picodrive | No comercial en parte del código (licencia tipo MAME) |
| ppsspp | GPL v2 o posterior |
| quicknes | LGPL v2.1 |
| smsplus | GPL v2 |
| snes9x2002 | No comercial (licencia Snes9x) |
| snes9x2010 | No comercial (licencia Snes9x) |

Código fuente de cada core: https://github.com/libretro (y buildbot.libretro.com para binarios).

## Otros componentes

- **PyQt6 / Qt / QtWebEngine (Chromium):** GPL v3 / LGPL / BSD según el módulo.
- **`office/` (WordCraft, editor de documentos en WebAssembly):** MIT o Apache-2.0
  (doble licencia). Los textos completos están en `office/LICENSE-MIT`,
  `office/LICENSE-APACHE` y `office/NOTICE` (avisos de las bibliotecas que incluye,
  como egui y wgpu). Deben conservarse al redistribuir.
  Copyright (c) 2026 ArtCraft Team and the WordCraft contributors.
  El nombre, wordmark y logos de ArtCraft son marcas registradas de ArtCraft Team y NO
  están cubiertos por la licencia de código abierto. El binario incluye fuentes
  (Source Sans/Serif, Inter, JetBrains Mono, fuentes japonesas) bajo SIL OFL 1.1 y datos
  de idioma (diccionarios y patrones de separación silábica) con sus propias licencias,
  detalladas en el `NOTICE`.
- **`blocklist_hosts.txt`:** ver `LICENSE-blocklist.txt`.
- **`tools/7zz.wasm`:** 7-Zip (GNU LGPL con partes BSD), https://www.7-zip.org/ — por verificar versión y licencia exacta.

## ROMs y BIOS

Este proyecto **no incluye ni distribuye ROMs ni BIOS** de consolas. Aporta los tuyos.
