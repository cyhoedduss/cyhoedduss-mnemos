from cyhoedduss.errors import ValidationError
import cyhoedduss.skills as skills_mod
from cyhoedduss.skills import SkillManager


def test_skill_manager_builtin_edit_and_reset(tmp_path, monkeypatch):
    monkeypatch.setattr(
        skills_mod,
        "BUILTIN_SKILLS",
        (("demo-bawaan", "Deskripsi asli", "Instruksi asli"),),
        raising=False,
    )
    mgr = SkillManager(tmp_path / "skills")
    mgr.create("demo-bawaan", "Deskripsi asli", "Instruksi asli")

    assert mgr.is_builtin("demo-bawaan") is True
    # Edit diizinkan
    edited = mgr.create("demo-bawaan", "Deskripsi baru", "Instruksi baru", overwrite=True)
    assert edited.description == "Deskripsi baru"
    assert edited.body == "Instruksi baru"

    # Hapus bawaan ditolak
    try:
        mgr.delete("demo-bawaan")
        assert False, "Seharusnya tidak boleh menghapus skill bawaan"
    except ValidationError:
        pass

    # Reset mengembalikan ke default
    restored = mgr.reset_builtin("demo-bawaan")
    assert restored.description == "Deskripsi asli"
    assert restored.body == "Instruksi asli"
