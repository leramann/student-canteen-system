import pytest

from ai_service import get_ai_recommendation

@pytest.mark.asyncio
async def test_ai_recommendation_with_menu():
    menu = [
        {"name": "Борщ"},
        {"name": "Плов"},
    ]

    result = await get_ai_recommendation("Обед", menu, [])

    assert "Борщ" in result
    assert "Плов" in result

@pytest.mark.asyncio
async def test_ai_recommendation_uses_only_first_five_dishes():
    menu = [{"name": f"Блюдо {i}"} for i in range(1, 8)]

    result = await get_ai_recommendation("", menu, [])

    for i in range(1, 6):
        assert f"Блюдо {i}" in result

    assert "Блюдо 6" not in result
    assert "Блюдо 7" not in result

@pytest.mark.asyncio
async def test_ai_recommendation_with_empty_menu():
    result = await get_ai_recommendation("", [], [])

    assert "Сейчас в меню есть:" in result
    assert result.endswith("есть: ")