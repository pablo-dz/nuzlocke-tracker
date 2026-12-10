#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <mgba/flags.h>
#include <mgba/core/core.h>
#include <mgba/core/log.h>
#include <mgba/core/scripting.h>
#include <mgba/internal/script/lua.h>
#include <mgba/script/context.h>

#if !defined(ENABLE_SCRIPTING) || !defined(USE_LUA)
#error "Build mGBA with Lua scripting enabled"
#endif

static bool script_failed;

static void log_message(struct mLogger* logger, int category, enum mLogLevel level,
                        const char* format, va_list args) {
    (void) logger;
    if (category == _mLOG_CAT_SCRIPT && (level & (mLOG_ERROR | mLOG_FATAL))) {
        script_failed = true;
    }
    if (level & (mLOG_WARN | mLOG_ERROR | mLOG_FATAL)) {
        fprintf(stderr, "%s: ", mLogCategoryName(category));
        vfprintf(stderr, format, args);
        fputc('\n', stderr);
    }
}

static void frame_ended(void* context) {
    mScriptContextTriggerCallback(context, "frame");
}

static void keys_read(void* context) {
    mScriptContextTriggerCallback(context, "keysRead");
}

static int run_script(struct mCore* core, const char* path, uint32_t frame_limit) {
    struct mScriptContext script;
    mScriptContextInit(&script);
    mScriptContextAttachStdlib(&script);
    mScriptContextAttachSocket(&script);
    mScriptContextAttachCore(&script, core);
    mScriptContextSetGlobal(&script, "testFrameBudget", mScriptValueCreateFromUInt(frame_limit));
    struct mScriptEngineContext* lua = mScriptContextRegisterEngine(&script, mSCRIPT_ENGINE_LUA);
    struct mCoreCallbacks callbacks = {
        .context = &script,
        .videoFrameEnded = frame_ended,
        .keysRead = keys_read,
    };
    core->addCoreCallbacks(core, &callbacks);

    int result = 2;
    if (!lua || !mScriptContextLoadFile(&script, path)) {
        fprintf(stderr, "Could not load Lua test: %s\n", path);
        result = script_failed ? 1 : 2;
        goto cleanup;
    }
    if (!lua->run(lua)) {
        result = 1;
        goto cleanup;
    }
    for (uint32_t i = 0; i < frame_limit && !script_failed; ++i) {
        // Run test-controlled resets and state loads between emulated frames.
        mScriptContextTriggerCallback(&script, "testBeforeFrame");
        if (script_failed) {
            break;
        }
        uint32_t before = core->frameCounter(core);
        core->runFrame(core);
        if (core->frameCounter(core) - before != 1) {
            fputs("The emulator did not advance one frame\n", stderr);
            goto cleanup;
        }
    }
    if (!script_failed) {
        mScriptContextTriggerCallback(&script, "testFinished");
    }
    result = script_failed ? 1 : 0;

cleanup:
    core->clearCoreCallbacks(core);
    core->setKeys(core, 0);
    mScriptContextDetachCore(&script);
    mScriptContextDeinit(&script);
    return result;
}

int main(int argc, char** argv) {
    if (argc != 5) {
        fprintf(stderr, "Usage: %s ROM SAVE_OR_DASH SCRIPT FRAMES\n", argv[0]);
        return 2;
    }
    char* end;
    unsigned long frames = strtoul(argv[4], &end, 10);
    if (*end || frames == 0 || frames > UINT32_MAX) {
        fputs("Invalid frame limit\n", stderr);
        return 2;
    }
    struct mLogger logger = { .log = log_message };
    mLogSetDefaultLogger(&logger);
    struct mCore* core = mCoreFind(argv[1]);
    if (!core || !core->init(core)) {
        fputs("Could not initialize mGBA for the test ROM\n", stderr);
        free(core);
        return 2;
    }
    mCoreInitConfig(core, "nuzlocke-test");
    mCoreConfigSetOverrideIntValue(&core->config, "skipBios", 1);
    mCoreLoadForeignConfig(core, &core->config);

    int result = 2;
    if (!mCoreLoadFile(core, argv[1]) ||
        (strcmp(argv[2], "-") != 0 && !mCoreLoadSaveFile(core, argv[2], true))) {
        fputs("Could not load the test ROM and save\n", stderr);
    } else {
        core->reset(core);
        printf("mGBA %s\n", MGBA_TEST_VERSION);
        result = run_script(core, argv[3], (uint32_t) frames);
    }
    mCoreConfigDeinit(&core->config);
    core->deinit(core);
    mLogSetDefaultLogger(NULL);
    return result;
}
