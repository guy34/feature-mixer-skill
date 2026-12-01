"""The core loop end to end (PRD user journeys 1-4)."""

from .support import AppTest


class JourneyTest(AppTest):
    def test_read_register_post_follow_feed_unfollow(self):
        """features: M01, M02, M03, M04, M05, M06, M07, M08, M09
        level: journey
        expect: a visitor reads, registers and posts; following brings another member's posts into the feed and
        unfollowing takes them out; the public list keeps everything"""
        self.register("bob")
        self.login("bob")
        self.post("bob writes", "first post")
        self.logout()

        page = self.client.get("/")  # 1. a visitor reads every post
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"bob writes", page.data)
        self.assertEqual(self.client.get("/feed").status_code, 302)  # the feed needs a login

        self.assertEqual(self.register("ann").status_code, 302)  # registers
        self.login("ann")
        self.post("ann writes", "hello")  # 2. writes a post
        self.client.post("/2/update", data={"title": "ann edits", "body": "hello again"})
        feed = self.client.get("/feed").data
        self.assertIn(b"ann edits", feed)
        self.assertNotIn(b"bob writes", feed)

        self.assertIn(b"Follow bob", self.client.get("/").data)  # 3. follows bob from his post
        self.client.post("/follow/bob")
        feed = self.client.get("/feed").data  # 4. the feed shows both, newest first
        self.assertIn(b"bob writes", feed)
        self.assertIn(b"ann edits", feed)

        self.client.post("/unfollow/bob")
        feed = self.client.get("/feed").data
        self.assertNotIn(b"bob writes", feed)
        self.assertEqual(self.client.post("/1/delete").status_code, 403)  # bob's post is not ann's to delete
        self.client.post("/2/delete")
        self.logout()
        page = self.client.get("/").data
        self.assertIn(b"bob writes", page)
        self.assertNotIn(b"ann edits", page)
