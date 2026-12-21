import unittest
from modules.imap_reply_detector import extract_message_ids

class ImapReplyTests(unittest.TestCase):
    def test_extract_ids(self):
        self.assertEqual(
            extract_message_ids("<abc@gmail.com> <def@gmail.com>"),
            {"abc@gmail.com","def@gmail.com"}
        )

    def test_empty(self):
        self.assertEqual(extract_message_ids(""), set())

if __name__ == "__main__":
    unittest.main()
