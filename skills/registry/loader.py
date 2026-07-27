"""Loader and query helper functions for the Upstream Skills Catalog."""

from pathlib import Path

import yaml

from skills.registry.schema import SkillCatalog, SkillEntry

DEFAULT_CATALOG_PATH = Path(__file__).parent / "catalog.yaml"


def get_catalog(catalog_path: Path | None = None) -> SkillCatalog:
    """Load and validate the skills catalog from a YAML file.

    Args:
        catalog_path: Optional custom path to the catalog.yaml file.
                      Defaults to the catalog.yaml adjacent to this module.

    Returns:
        A validated SkillCatalog Pydantic model instance.

    Raises:
        FileNotFoundError: If the YAML file does not exist.
        pydantic.ValidationError: If the YAML structure fails schema validation.
    """
    target_path = catalog_path or DEFAULT_CATALOG_PATH
    if not target_path.exists():
        raise FileNotFoundError(f"Skills catalog file not found at: {target_path}")

    with open(target_path, encoding="utf-8") as f:
        raw_data = yaml.safe_load(f)

    return SkillCatalog.model_validate(raw_data)


def get_skill_by_id(skill_id: str, catalog: SkillCatalog | None = None) -> SkillEntry | None:
    """Retrieve a specific skill entry by its unique ID.

    Args:
        skill_id: The ID of the skill to search for (e.g., 'hyperframes-core').
        catalog: Optional pre-loaded SkillCatalog. If None, loads the default catalog.

    Returns:
        The matching SkillEntry or None if not found.
    """
    cat = catalog or get_catalog()
    for skill in cat.skills:
        if skill.id == skill_id:
            return skill
    return None


def get_skills_by_category(category: str, catalog: SkillCatalog | None = None) -> list[SkillEntry]:
    """Retrieve all skill entries belonging to a specific functional category.

    Args:
        category: The category to filter by (e.g., 'composition_2d', 'processing').
        catalog: Optional pre-loaded SkillCatalog. If None, loads the default catalog.

    Returns:
        A list of matching SkillEntry instances.
    """
    cat = catalog or get_catalog()
    return [skill for skill in cat.skills if skill.category == category]


def get_skills_by_adapter(adapter_id: str, catalog: SkillCatalog | None = None) -> list[SkillEntry]:
    """Retrieve all skill entries handled by a specific internal adapter.

    Args:
        adapter_id: The ID of the adapter (e.g., 'video-use-adapter').
        catalog: Optional pre-loaded SkillCatalog. If None, loads the default catalog.

    Returns:
        A list of matching SkillEntry instances.
    """
    cat = catalog or get_catalog()
    return [skill for skill in cat.skills if skill.adapter_id == adapter_id]


def verify_all_adapters_required(catalog: SkillCatalog | None = None) -> bool:
    """Verify that every skill in the catalog explicitly requires an adapter per ADR 0003.

    Args:
        catalog: Optional pre-loaded SkillCatalog. If None, loads the default catalog.

    Returns:
        True if all skills have adapter_required=True, otherwise False.
    """
    cat = catalog or get_catalog()
    return all(skill.adapter_required for skill in cat.skills)
