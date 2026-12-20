from concierge.db.uow import UnitOfWork


async def test_lookups_work_past_the_bound_parameter_limit(session_factory):
    keys = [f"{i:064x}" for i in range(70_000)]  # more than one statement may bind
    rows = [{"key": k, "model": "m", "dim": 1, "vector": b"\0\0\0\0"} for k in keys[::1000]]
    async with UnitOfWork(session_factory) as uow:
        await uow.embedding_cache.insert_missing(rows)

    async with UnitOfWork(session_factory) as uow:
        assert await uow.embedding_cache.existing_keys(keys) == set(keys[::1000])
        assert len(await uow.embedding_cache.vectors(keys)) == 70
