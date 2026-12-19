# B2UE — Blender animatics in Unreal Engine

**English** · [Русский](README.ru.md)

![The same robot jump in a Blender viewport and an Unreal Engine shot, connected by a camera path and a Sequencer timeline](docs/B2UE.jpg)

B2UE turns a Blender camera edit into editable shots in Unreal Engine Sequencer. Each Blender scene with a camera gets its own map and Level Sequence, including still scenes and scenes with only a camera.

* **Blender extension** samples camera motion and lens settings, reads cuts from timeline markers, and exports visible meshes and animation.
* **Unreal Editor plugin** builds the shot sequence, imports the environment and characters, and adds preview lighting.
* **Camera updates** let you revise shots in Blender and update the edit in Unreal while keeping the existing geometry, animation clips and custom tracks.

## Requirements

Tested with Blender 5.3.0 and Unreal Editor 5.8.4 on macOS. Set Blender’s unit scale to one metre per unit for geometry export. Building the two plugin archives from source requires Python 3.

## Installation

If you already have the B2UE bundle, unpack it and skip the build step. Otherwise, run the following from the repository root.

```sh
python3 release.py
```

The bundle is written to `dist/B2UE-0.6.0.zip`. You can also install the two ZIP files directly from `dist/`.

1. **Blender** — open **Edit → Preferences → Add-ons → Install from Disk**, select `b2ue_cameras.zip` and enable **Blender to Unreal**.
2. **Unreal Engine** — close the editor and extract `B2UE.zip` into the project’s `Plugins/` directory. Check that `Plugins/B2UE/B2UE.uplugin` sits under the project root. Reopen the project and look for **Tools → Import Blender Scene…**.

## First transfer

The Blender panel is in Russian. The labels below match the installed extension.

1. Save a working copy of the `.blend` file. In Object Mode, press **N** in the 3D Viewport and open **B2UE**. Choose a new output directory.
2. Leave **Все сцены с камерами** (all scenes with cameras) enabled, or turn it off for the active scene only. Each scene uses its own frame range and frame rate by default.
3. Click **Проверить сцену** (check scene), then **Опубликовать сцену с USD** (publish scene with USD). When new IDs are needed, confirming the default settings **saves all current changes to the Blender file**.
4. Save the current Unreal map. Choose **Tools → Import Blender Scene…**, select the file below, and enter a new Content Folder such as `/Game/Animatics/Test01`. Leave **Include Geometry** enabled.

   | What you exported | File to select |
   | --- | --- |
   | One scene | `cameras.json` |
   | Several scenes | `scenes.json` in the output directory |
   | One scene from a batch | `cameras.json` in that scene’s folder |

5. Open the scene’s **Animatic** map and **LS_Animatic** sequence. Lock the viewport to **Camera Cuts** and press Play. Frame 0 corresponds to the first exported Blender frame.

Keep the publication directory together when moving it. The import report in `Saved/B2UE/` lists each map and sequence.

## What gets transferred

| Blender data | Format | Unreal result |
| --- | --- | --- |
| Cameras, lens animation and cuts | JSON | Editable camera keys and shot sections |
| Static geometry and display colours | USD | USD Stage Actor with a project-local source layer |
| Skinned characters | FBX | Skeletal Mesh and animation clips |
| Complex deformations and changing topology | Alembic | Geometry Cache tracks |

To update cameras, use **Опубликовать камеры** (publish cameras) in Blender. In Unreal, select the updated JSON, keep the original Content Folder and enable **Update Cameras Only**. Keep the same frame rate and frame range for existing motion clips.

## Limitations

* The default combined skeleton bakes world-space poses. Turn off **Общий скелет в мировых координатах** to retain the hierarchy of a simple rig.
* Preview lights and opaque colours approximate the scene. Blender lights, shader graphs and transparency do not transfer automatically.
* Check visibility changes and moving collection instances by hand. Russian names are transliterated for Unreal.

## Testing and development

Run `bash research/run_menu.sh` on macOS to test both installed plugins in a temporary project. The multi-scene test checks independent maps, frame rates, camera updates and reopening. A separate production test transferred 866 meshes and verified the active camera on all 417 frames across six shots.

[Blender extension](addon/) · [Unreal plugin](unreal/) · [Camera format](camera/FORMAT.md) · [Test results](research/pilot/plugins.md) · [Development plan](PIPELINE.md) · [Alternative tools](docs/comparison.ru.md)

The detailed engineering notes are in Russian.

## Licensing and credits

The [Blender extension](addon/blender_manifest.toml) and the Python modules packaged with it by [the build script](addon/build.py) are distributed under [GPL-3.0-or-later](addon/COPYING). There is no repository-wide license. No separate reuse license is granted here for the Unreal plugin as a whole, the documentation or the cover illustration.

The [comparison test](research/camera_unreal.py) uses short excerpts from [Blender For UnrealEngine 4.4.8](https://github.com/xavier150/Blender-For-UnrealEngine-Addons/blob/ea415063a014ac519e9f9f80e5e7a4458b2356a2/blender_for_unrealengine/bfu_import_module/sequencer_import.py) by Xavier Loux (BleuRaven), [GPL-3.0-or-later](addon/COPYING), to locate lines for an in-memory timing experiment. Neither plugin ships with BFU.

B2UE is an independent project. Blender and Unreal Engine are installed separately. B2UE does not include Epic engine code or assets.
