from django.test import SimpleTestCase

from core.public_pagination import MAX_PAGE_SIZE, paginate_rows


class PublicPaginationTests(SimpleTestCase):
    def test_pages_are_bounded_stable_and_report_navigation(self):
        rows = list(range(27))
        first, metadata = paginate_rows(rows, 1, 12)
        second, second_metadata = paginate_rows(rows, 2, 12)
        last, last_metadata = paginate_rows(rows, 3, 12)
        self.assertEqual(first, list(range(12)))
        self.assertEqual(second, list(range(12, 24)))
        self.assertEqual(last, [24, 25, 26])
        self.assertEqual(metadata["count"], 27)
        self.assertTrue(metadata["has_next"])
        self.assertFalse(metadata["has_previous"])
        self.assertTrue(second_metadata["has_previous"])
        self.assertFalse(last_metadata["has_next"])
        self.assertLessEqual(len(first), MAX_PAGE_SIZE)

    def test_empty_and_out_of_range_pages_are_empty_without_duplicate_rows(self):
        empty, metadata = paginate_rows([], 1, 12)
        past_end, later_metadata = paginate_rows([1, 2], 4, 12)
        self.assertEqual(empty, [])
        self.assertEqual(past_end, [])
        self.assertFalse(metadata["has_next"])
        self.assertFalse(later_metadata["has_previous"])
