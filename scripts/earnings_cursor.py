"""Send the same saved reporting windows through each earnings paginator."""
import asyncio
import json

from polymarket._internal.actions.perps.builders import list_earnings
from polymarket.errors import UnexpectedResponseError


class EarningsSample:
    def __init__(self, value):
        self.value = value

    async def get_json(self, path, *, params):
        assert path == "/v1/account/builder-earnings"
        assert not any(params.values())
        return self.value


async def main():
    cases = []
    for more in [False, True]:
        for metadata in [{}, {"cursor": "A/B="}, {"cursor": None}, {"cursor": ""}, {"cursor": 2}]:
            sample = dict(start_timestamp=0, end_timestamp=500, as_of_sequence=99, data=[], more=more, **metadata)
            cases.append(sample)
            cursor = metadata.get("cursor")
            accepted = cursor == "A/B=" or (cursor is None and not more)
            try:
                page = await list_earnings(EarningsSample(sample)).first_page()
            except UnexpectedResponseError:
                assert not accepted, sample
            else:
                assert accepted and page.has_more is more and page.next_cursor == cursor, sample
                assert not page.limit_reached and page.total_count is None
                assert page.snapshot.as_of_sequence == 99 and page.items == ()
    print(json.dumps(cases))


if __name__ == "__main__":
    asyncio.run(main())
