"""Shared checks on persisted user work and active shot bindings."""
import json

import unreal as u


def check_editorial(world, sequence, root, expected):
    def actors(cls):
        return u.GameplayStatics.get_all_actors_of_class(world, cls)

    lamp, = actors(u.DirectionalLight)
    assert lamp.get_component_by_class(u.DirectionalLightComponent).intensity == 4.
    assert len(actors(u.SkeletalMeshActor)) == 1
    skeletal, = [t for b in sequence.get_bindings() for t in b.get_tracks()
                 if isinstance(t, u.MovieSceneSkeletalAnimationTrack)]
    clip_section, = skeletal.get_sections()
    assert clip_section.get_start_frame() == 101 and clip_section.get_end_frame() == 110
    assert isinstance(clip_section.get_editor_property("params").get_editor_property("animation"), u.AnimSequence)
    stage, = actors(u.UsdStageActor)
    layer = stage.get_editor_property("root_layer").file_path
    assert layer == "Content/Animatics/Combined/Source/geometry.usdc" and (root / layer).is_file(), layer
    package = json.loads((root / layer).with_name("cameras.json").read_text())
    assert package == expected
    owner, = actors(u.LevelSequenceActor)
    assert owner.get_sequence() == sequence
    track, = sequence.find_tracks_by_type(u.MovieSceneCinematicShotTrack)
    assert len(track.get_sections()) == len(package["shots"]) == 3
    for section in track.get_sections():
        layers = section.get_sequence().find_tracks_by_exact_type(u.MovieSceneSubTrack)
        assert len(layers) == 3
        assert {t.get_sections()[0].get_sequence().get_name().split("_")[0] for t in layers} == {
            "Animation", "Light", "VFX"}
    child = min(track.get_sections(), key=lambda s: s.get_start_frame()).get_sequence()
    for seq in [sequence, child, *(t.get_sections()[0].get_sequence()
                                  for t in child.find_tracks_by_exact_type(u.MovieSceneSubTrack))]:
        assert sum(str(t.get_display_name()) == "Manual" for t in seq.get_tracks()) == 1
    return layer, package
