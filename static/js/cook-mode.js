(function () {
    const toggle = document.getElementById('cook-mode-toggle');
    const track = document.getElementById('cook-mode-track');
    const thumb = document.getElementById('cook-mode-thumb');
    const dot = document.getElementById('cook-mode-dot');

    if (!toggle || !track || !thumb || !dot) return;

    // Gracefully hide if Screen Wake Lock API is not supported
    if (!('wakeLock' in navigator)) {
        toggle.classList.add('hidden');
        return;
    }

    toggle.classList.remove('hidden');

    const DEFAULT_TITLE = 'Keep your screen awake while you cook';
    const ACTIVE_TITLE = 'Cook Mode active — keeping your screen awake';
    const ERROR_TITLE = 'Unable to keep screen awake on this device';

    let wakeLock = null;
    let cookModeEnabled = false;

    function setSwitchUI(isOn, tooltip) {
        toggle.setAttribute('aria-checked', String(isOn));
        toggle.title = tooltip || (isOn ? ACTIVE_TITLE : DEFAULT_TITLE);

        if (isOn) {
            toggle.classList.remove(
                'border-stone-200', 'dark:border-stone-700/70',
                'bg-stone-50', 'dark:bg-stone-800/50',
                'hover:bg-stone-100', 'dark:hover:bg-stone-800',
                'text-stone-700', 'dark:text-stone-300'
            );
            toggle.classList.add(
                'border-[#20C997]/60', 'bg-[#20C997]/10',
                'text-[#18a078]', 'dark:text-[#20C997]',
                'shadow-[0_0_10px_rgba(32,201,151,0.18)]'
            );
            track.classList.remove('bg-stone-400', 'dark:bg-stone-600');
            track.classList.add('bg-[#20C997]');
            thumb.classList.remove('translate-x-0.5');
            thumb.classList.add('translate-x-3.5');
            dot.classList.remove('bg-stone-400/60', 'dark:bg-stone-500/60');
            dot.classList.add('bg-[#20C997]');
        } else {
            toggle.classList.remove(
                'border-[#20C997]/60', 'bg-[#20C997]/10',
                'text-[#18a078]', 'dark:text-[#20C997]',
                'shadow-[0_0_10px_rgba(32,201,151,0.18)]'
            );
            toggle.classList.add(
                'border-stone-200', 'dark:border-stone-700/70',
                'bg-stone-50', 'dark:bg-stone-800/50',
                'hover:bg-stone-100', 'dark:hover:bg-stone-800',
                'text-stone-700', 'dark:text-stone-300'
            );
            track.classList.remove('bg-[#20C997]');
            track.classList.add('bg-stone-400', 'dark:bg-stone-600');
            thumb.classList.remove('translate-x-3.5');
            thumb.classList.add('translate-x-0.5');
            dot.classList.remove('bg-[#20C997]');
            dot.classList.add('bg-stone-400/60', 'dark:bg-stone-500/60');
        }
    }

    async function acquireWakeLock() {
        try {
            wakeLock = await navigator.wakeLock.request('screen');
            wakeLock.addEventListener('release', function () {
                wakeLock = null;
            });
            return true;
        } catch (err) {
            wakeLock = null;
            return false;
        }
    }

    async function releaseWakeLock() {
        if (wakeLock !== null) {
            try {
                await wakeLock.release();
            } catch (err) {
                // Ignore release errors during teardown
            } finally {
                wakeLock = null;
            }
        }
    }

    toggle.addEventListener('click', async function () {
        if (!cookModeEnabled) {
            cookModeEnabled = true;
            const acquired = await acquireWakeLock();
            if (acquired) {
                setSwitchUI(true, ACTIVE_TITLE);
            } else {
                cookModeEnabled = false;
                setSwitchUI(false, ERROR_TITLE);
            }
        } else {
            cookModeEnabled = false;
            await releaseWakeLock();
            setSwitchUI(false, DEFAULT_TITLE);
        }
    });

    document.addEventListener('visibilitychange', async function () {
        if (cookModeEnabled && document.visibilityState === 'visible' && wakeLock === null) {
            const acquired = await acquireWakeLock();
            if (acquired) {
                setSwitchUI(true, ACTIVE_TITLE);
            }
        }
    });

    window.addEventListener('beforeunload', function () {
        cookModeEnabled = false;
        if (wakeLock !== null) {
            wakeLock.release().catch(function () {});
            wakeLock = null;
        }
    });
})();
