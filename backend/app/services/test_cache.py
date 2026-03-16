import json
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from app.services.cache import get_revenue_summary

class TestGetRevenueSummary(IsolatedAsyncioTestCase):
    async def test_get_revenue_summary_fetches_fresh_when_cache_miss(self):
        property_id = "prop-001"
        tenant_id = "tenant-a"
        expected_result = {
            "property_id": property_id,
            "total": 1916.667,
            "currency": "USD",
            "count": 4,
        }

        with (
            patch("app.services.cache.redis_client") as mock_redis,
            patch(
                "app.services.reservations.calculate_total_revenue",
                new=AsyncMock(return_value=expected_result),
            ) as mock_calculate,
        ):
            mock_redis.get = AsyncMock(return_value=None)
            mock_redis.setex = AsyncMock()

            result = await get_revenue_summary(property_id, tenant_id)

            self.assertEqual(result, expected_result)
            mock_redis.get.assert_awaited_once_with(f"revenue:{tenant_id}:{property_id}")
            mock_calculate.assert_awaited_once_with(property_id, tenant_id)
            mock_redis.setex.assert_awaited_once_with(
                f"revenue:{tenant_id}:{property_id}",
                300,
                json.dumps(expected_result),
            )

    async def test_get_revenue_summary_fetches_from_cache(self):
        property_id = "prop-001"
        tenant_id = "tenant-a"
        cached_result = {
            "property_id": property_id,
            "total": 1916.667,
            "currency": "USD",
            "count": 4,
        }

        with (
            patch("app.services.cache.redis_client") as mock_redis,
            patch(
                "app.services.reservations.calculate_total_revenue",
                new=AsyncMock(),
            ) as mock_calculate,
        ):
            mock_redis.get = AsyncMock(return_value=json.dumps(cached_result))
            mock_redis.setex = AsyncMock()

            result = await get_revenue_summary(property_id, tenant_id)

            self.assertEqual(result, cached_result)
            mock_redis.get.assert_awaited_once_with(f"revenue:{tenant_id}:{property_id}")
            mock_calculate.assert_not_awaited()
            mock_redis.setex.assert_not_awaited()

    async def test_get_revenue_summary_separates_cache_by_tenant_for_same_property_id(self):
        property_id = "prop-001"
        tenant_a = "tenant-a"
        tenant_b = "tenant-b"

        tenant_a_result = {
            "property_id": property_id,
            "total": 1916.667,
            "currency": "USD",
            "count": 4,
        }
        tenant_b_result = {
            "property_id": property_id,
            "total": 0,
            "currency": "USD",
            "count": 0,
        }

        cache_store = {}

        async def mock_get(key):
            return cache_store.get(key)

        async def mock_setex(key, ttl, value):
            cache_store[key] = value

        with (
            patch("app.services.cache.redis_client") as mock_redis,
            patch(
                "app.services.reservations.calculate_total_revenue",
                new=AsyncMock(side_effect=[tenant_a_result, tenant_b_result]),
            ) as mock_calculate,
        ):
            mock_redis.get = AsyncMock(side_effect=mock_get)
            mock_redis.setex = AsyncMock(side_effect=mock_setex)

            result_a_first = await get_revenue_summary(property_id, tenant_a)
            result_b_first = await get_revenue_summary(property_id, tenant_b)
            result_a_second = await get_revenue_summary(property_id, tenant_a)
            result_b_second = await get_revenue_summary(property_id, tenant_b)

            self.assertEqual(result_a_first, tenant_a_result)
            self.assertEqual(result_b_first, tenant_b_result)
            self.assertEqual(result_a_second, tenant_a_result)
            self.assertEqual(result_b_second, tenant_b_result)

            self.assertEqual(mock_calculate.await_count, 2)
            mock_calculate.assert_any_await(property_id, tenant_a)
            mock_calculate.assert_any_await(property_id, tenant_b)

            self.assertEqual(
                cache_store[f"revenue:{tenant_a}:{property_id}"],
                json.dumps(tenant_a_result),
            )
            self.assertEqual(
                cache_store[f"revenue:{tenant_b}:{property_id}"],
                json.dumps(tenant_b_result),
            )