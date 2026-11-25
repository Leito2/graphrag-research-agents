from researchcore.graph.schema import STRUCTURAL_RELS


def test_structural_layer_is_the_obsidian_vault():
    assert {"LINKS_TO", "IN_FOLDER", "TAGGED", "EMBEDS"} <= set(STRUCTURAL_RELS)


def test_links_to_may_target_a_folder():
    assert "Folder" in STRUCTURAL_RELS["LINKS_TO"][1].split("|")      # 11% of the vault links course folders
