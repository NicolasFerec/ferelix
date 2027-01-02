module.exports =
  process.env.FERELIX_TEST_4K === "1"
    ? { width: 3840, height: 2160 }
    : { width: 1280, height: 720 };
