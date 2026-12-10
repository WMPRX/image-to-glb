# image-to-glb-asset

> 🇹🇷 **Türkçe açıklama aşağıdadır** | 🇬🇧 **English documentation below**

---

## 🇹🇷 Türkçe

**image-to-glb-asset**, 2D referans görsellerden veya metin tariflerinden; oyun motorlarına hazır, modüler **Binary glTF 2.0 (`.glb`)** 3D asset paketleri, gömülü prosedürel PBR dokular ve 4 açılı gerçek model önizlemeleri üreten açık bir **Agent Skill** paketidir (`SKILL.md` + saf Python yardımcı araç seti).

**Claude (Claude.ai & Claude Code)**, **OpenAI Codex**, **Cursor**, **Gemini** ve açık [Agent Skills](https://agentskills.io) standardını destekleyen tüm yapay zeka araçlarıyla uyumludur.

### Özellikler

- **Ağır 3D Bağımlılığı Yok:** Sadece `numpy` ve `Pillow` ile her ortamda çalışır (Blender, `trimesh` veya GPU gerekmez).
- **Modüler Sahne Hiyerarşisi:** Binaları, zemini, çevre objelerini ve hareketli parçaları (yel değirmeni pervanesi, tekerlekler, kapılar, araçlar) ayrı glTF düğümleri (*node*) olarak ve yerel pivot noktalarıyla üretir.
- **Gömülü Prosedürel PBR Dokular:** Ahşap, çatı kiremidi, paslı metal, taş, tuğla, beton, bitki örtüsü ve toprak katmanı gibi PNG dokuları doğrudan `.glb` dosyasının içine gömer.
- **Doğrulanmış Geometri:** Tüm üçgenlerde dışa dönük CCW yüzey normal kontrolü ve katı glTF 2.0 ikili dosya doğrulaması yapar.
- **Dahili 4 Açılı 3D Önizleme Motoru:** Z-buffer, sRGB-lineer renk dönüşümü, ACES filmik ton eşleme ve saydamlık destekli yazılım rasterizer ile gerçek `.glb` geometrisinin 4 farklı açıdan önizlemesini oluşturur.
- **Oyun Motorlarına Hazır:** Y-Up eksenli, metrik ölçekli (`1 birim = 1 metre`) çıktılar **Unity**, **Unreal Engine 5**, **Godot 4** ve **Blender** ile doğrudan uyumludur.

### Kurulum ve Kullanım

#### 1. Claude.ai (Web / Masaüstü)
1. Bu depoyu `image-to-glb-asset/` klasörünü içerecek şekilde `.zip` dosyası olarak indirin.
2. **Settings → Capabilities → Skills** (veya Custom Skills) bölümünden `.zip` dosyasını yükleyin.
3. Örnek istem: *"Bu görseli oyunum için modüler bir .glb 3D asset paketine dönüştür ve 4 açılı önizlemesini göster."*

#### 2. Claude Code (CLI)
```bash
# Kişisel (tüm projeler için)
cp -r image-to-glb-asset ~/.claude/skills/

# Proje bazlı
mkdir -p .claude/skills && cp -r image-to-glb-asset .claude/skills/
```

#### 3. OpenAI Codex (CLI / Uygulama)
```bash
# Kullanıcı bazlı
mkdir -p ~/.codex/skills && cp -r image-to-glb-asset ~/.codex/skills/

# Depo bazlı (.agents/skills)
mkdir -p .agents/skills && cp -r image-to-glb-asset .agents/skills/
```

#### 4. Yerel Python Testi
```bash
pip install -r requirements.txt
python examples/build_example_windmill.py
```
Çıktılar `output/windmill_tower_asset.zip` ve `output/windmill_tower_preview.png` olarak oluşur.

---

## 🇬🇧 English

An open **Agent Skill** (`SKILL.md` + reusable pure-Python toolkit) that turns 2D reference images or text descriptions into modular, game-ready **Binary glTF 2.0 (`.glb`)** 3D asset packs with embedded procedural PBR textures and 4-angle rendered previews.

Compatible with **Claude (Claude.ai & Claude Code)**, **OpenAI Codex**, **Cursor**, **Gemini**, and any agent supporting the [Agent Skills](https://agentskills.io) format.

### Features

- **Zero Heavy 3D Dependencies:** Runs anywhere with just `numpy` and `Pillow` (no Blender, `trimesh`, or GPU required).
- **Modular Scene Hierarchy:** Splits buildings, terrain, props, and animatable parts (windmill blades, wheels, doors) into independent glTF nodes with clean local pivots.
- **Embedded Procedural PBR Textures:** Generates tiled PNG textures (wood, roof tiles, rusted metal, stone, brick, concrete, foliage, ground strata) directly inside the `.glb` binary.
- **Validated Geometry:** Automatic outward CCW winding verification and strict glTF 2.0 header/chunk/buffer validation.
- **Built-in 4-Angle 3D Preview Renderer:** Software rasterizer with Z-buffer, sRGB-to-linear texture decoding, ACES filmic tone mapping, and alpha blending to visually verify the real `.glb` geometry.
- **Game Engine Ready:** Y-Up metric scale (`1 unit = 1 meter`) ready for **Unity**, **Unreal Engine 5**, **Godot 4**, and **Blender**.

### Repository Structure

```text
image-to-glb-asset/
├── SKILL.md                         # Agent Skill definition (YAML frontmatter + workflow)
├── scripts/
│   └── glb_toolkit.py               # MeshBuilder, PBR textures, GLB packer, 4-angle rasterizer
├── examples/
│   └── build_example_windmill.py    # Working runnable demo
├── requirements.txt                 # numpy, Pillow
├── LICENSE                          # MIT License
└── README.md                        # Bilingual documentation (TR / EN)
```

### Installation & Usage

#### 1. Claude.ai (Web / Desktop App)
1. Keep this skill packaged as a `.zip` file containing the `image-to-glb-asset/` folder.
2. Open **Settings → Capabilities → Skills** and upload the `.zip` file.
3. Ask Claude: *"Convert this image into a modular .glb 3D game asset and show a 4-angle preview."*

#### 2. Claude Code (CLI)
```bash
# Personal (all projects)
cp -r image-to-glb-asset ~/.claude/skills/

# Project-scoped
mkdir -p .claude/skills && cp -r image-to-glb-asset .claude/skills/
```

#### 3. OpenAI Codex (CLI / App)
```bash
# User-level
mkdir -p ~/.codex/skills && cp -r image-to-glb-asset ~/.codex/skills/

# Repository-level (.agents/skills)
mkdir -p .agents/skills && cp -r image-to-glb-asset .agents/skills/
```

#### 4. Standalone Python Test
```bash
pip install -r requirements.txt
python examples/build_example_windmill.py
```
This outputs `output/windmill_tower_asset.zip` and `output/windmill_tower_preview.png`.

### Example Prompts

- *"Convert this reference image into a game-ready modular `.glb` asset pack for Godot 4 and render a 4-angle preview."*
- *"Create a low-poly medieval stone lighthouse `.glb` with a glowing lantern room and separate rotating light beacon."*
- *"Bu görseli oyunum için modüler bir `.glb` 3D asset paketine dönüştür ve 4 açılı önizlemesini göster."*

## License

MIT License — see [LICENSE](LICENSE) for details.

## GLB Studio (web arayüzü)

Skili tarayıcıdan kullanmak için hazır bir web studio: görsel yükle → 3D `.glb` üret → tarayıcıda döndür/incele → indir.

```bash
pip install -r requirements.txt
python studio/server.py            # http://127.0.0.1:8765
python studio/server.py --port 9000 --host 0.0.0.0
```

Ek bağımlılık yok (sunucu yalnızca Python standart kütüphanesi + numpy + Pillow; three.js `studio/static/vendor/` içinde, internet gerekmez).

| Yöntem | Girdi | Sonuç |
|---|---|---|
| Siluet → Şişirilmiş | görsel | Arka planı ayıklayıp ön/arka kaplamalı yumuşak hacim |
| Kabartma | görsel | Parlaklık → derinlik (litofan/relief levha) |
| Döndürme | görsel | Siluet profilini Y ekseninde döndürür (vazo, kule, şişe) |
| Şablonlar | açıklama (+ opsiyonel görsel paleti) | Yel değirmeni, ahşap kulübe, deniz feneri, çam ormanı; modüler düğümler, pivotlu parçalar |

Özellikler: parametre kaydırıcıları, canlı 3D görüntüleyici (orbit, tel kafes, ızgara, otomatik döndürme, arka plan, ekran görüntüsü), düğüm hiyerarşisini aç/kapa, `.glb` + `.zip` (README ile) + 4 açılı önizleme PNG indirme, oturum geçmişi, yerel `.glb` açma. Çıktılar `output/studio/` altına yazılır.
