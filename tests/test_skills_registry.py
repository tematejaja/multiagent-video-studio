"""Unit tests for the Upstream Skills Catalog and Registry."""

import pytest
from pydantic import ValidationError

from skills.registry.loader import (
    get_catalog,
    get_skill_by_id,
    get_skills_by_adapter,
    get_skills_by_category,
    verify_all_adapters_required,
)
from skills.registry.schema import RoutingRules, SkillEntry


def test_catalog_loading_and_validation() -> None:
    """Test that the official catalog.yaml loads and passes Pydantic validation cleanly."""
    catalog = get_catalog()
    assert catalog.version == "1.0"
    assert len(catalog.skills) >= 10  # We registered 13 skills
    assert any(skill.id == "hyperframes-core" for skill in catalog.skills)
    assert any(skill.id == "remotion" for skill in catalog.skills)
    assert any(skill.id == "video-understand" for skill in catalog.skills)


def test_adr_0003_enforcement() -> None:
    """Test that all registered upstream skills strictly require an adapter per ADR 0003."""
    catalog = get_catalog()
    assert verify_all_adapters_required(catalog) is True
    for skill in catalog.skills:
        assert skill.adapter_required is True
        assert skill.adapter_id != ""


def test_invalid_skill_entry_without_adapter() -> None:
    """Test that registering an upstream skill without adapter_required fails validation."""
    with pytest.raises(ValidationError) as exc_info:
        SkillEntry(
            id="test-illegal-skill",
            name="Illegal Skill",
            category="analysis",
            upstream_owner="Unknown",
            repository_url="https://github.com/example/illegal",
            selected_version_or_commit="v1.0.0",
            license="MIT",
            adapter_required=False,  # This must trigger ADR 0003 violation
            adapter_id="none",
            capabilities=["direct call"],
            limitations=["none"],
            security_considerations=["none"],
            routing_rules=RoutingRules(primary_use_case="illegal testing"),
        )
    assert "ADR 0003 violation" in str(exc_info.value)


def test_query_helpers() -> None:
    """Test retrieving skills by ID, category, and adapter ID."""
    catalog = get_catalog()

    # Query by ID
    hf_core = get_skill_by_id("hyperframes-core", catalog)
    assert hf_core is not None
    assert hf_core.name == "HyperFrames Core"
    assert hf_core.category == "composition_2d"

    # Query non-existent ID
    missing = get_skill_by_id("non-existent-skill", catalog)
    assert missing is None

    # Query by category
    rendering_skills = get_skills_by_category("rendering", catalog)
    assert len(rendering_skills) >= 1
    assert any(s.id == "remotion-render" for s in rendering_skills)

    # Query by adapter ID
    vu_skills = get_skills_by_adapter("video-use-adapter", catalog)
    assert len(vu_skills) >= 3  # video-understand, video-edit, video-download
    assert all(s.adapter_id == "video-use-adapter" for s in vu_skills)
