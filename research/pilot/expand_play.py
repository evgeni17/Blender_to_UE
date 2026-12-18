"""Start the master in game mode for a fixed-frame playback capture."""
from pathlib import Path
import unreal as u

lab = Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).parent
assert u.get_editor_subsystem(u.LevelEditorSubsystem).load_level("/Game/Expanded/Animatic")
world = u.get_editor_subsystem(u.UnrealEditorSubsystem).get_editor_world()
seq = u.load_asset("/Game/Expanded/LS_Animatic")
actor = u.get_editor_subsystem(u.EditorActorSubsystem).spawn_actor_from_class(u.LevelSequenceActor,u.Vector())
actor.set_sequence(seq)
settings = actor.get_editor_property("playback_settings")
settings.set_editor_property("auto_play",True)
actor.set_editor_property("playback_settings",settings)
assert u.EditorLoadingAndSavingUtils.save_map(world,"/Game/Expanded/Animatic")
(lab/"play.json").write_text('{"autoplay":true}')
