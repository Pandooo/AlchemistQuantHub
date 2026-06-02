from data.pipeline.sources.ricequant.pipeline import RqPipeline


def test_update_all_respects_exclude(tmp_path):
    pipeline = RqPipeline.__new__(RqPipeline)
    pipeline.cfg = {
        "datasets": {
            "keep_a": {},
            "cn_indx_component": {},
            "cn_indx_weight": {},
            "keep_b": {},
        }
    }

    class Quota:
        def should_stop(self):
            return False

    class Storage:
        cache_root = tmp_path

        def get_cached_years(self, dataset):
            return [2026]

    seen = []
    pipeline.quota = Quota()
    pipeline.storage = Storage()
    pipeline.update_dataset = seen.append

    result = pipeline.update_all(exclude={"cn_indx_component", "cn_indx_weight"})

    assert seen == ["keep_a", "keep_b"]
    assert result == {
        "updated": ["keep_a", "keep_b"],
        "skipped": ["cn_indx_component", "cn_indx_weight"],
        "quota_stopped": False,
    }
