import os
import threading
import uuid

import pytest

from mammoth_os.owner_execution import ContainerExecutor


@pytest.mark.parametrize(("profile", "path", "passing", "failing"), [
    ("python_pytest", "tests/test_fixture.py",
     b"def test_fixture():\n    assert 1 + 1 == 2\n",
     b"def test_fixture():\n    assert 1 + 1 == 3\n"),
    ("node_test", "tests/fixture.test.js",
     b"const test = require('node:test'); const assert = require('node:assert/strict');\ntest('fixture', () => assert.equal(1 + 1, 2));\n",
     b"const test = require('node:test'); const assert = require('node:assert/strict');\ntest('fixture', () => assert.equal(1 + 1, 3));\n"),
])
def test_reviewed_validation_image_runs_and_rejects_failure(profile, path, passing, failing):
    image = os.environ.get("MAMMOTH_OWNER_VALIDATION_TEST_IMAGE")
    if not image:
        pytest.skip("Set MAMMOTH_OWNER_VALIDATION_TEST_IMAGE to a reviewed local image digest.")
    executor = ContainerExecutor(image, timeout=30)
    readiness = executor.readiness()
    assert readiness["ready"], readiness.get("reason")
    assert readiness["profiles"][profile] is True
    for contents, expected in ((passing, True), (failing, False)):
        name = f"mammoth-owner-exec-{uuid.uuid4().hex[:24]}-candidate"
        result = executor.run({path: contents}, profile, threading.Event(), container_name=name)
        assert result["passed"] is expected, result
        if expected:
            assert result["tests_detected"], result
        assert not result["error"], result
