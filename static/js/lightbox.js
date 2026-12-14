(function () {
    let currentImgIndex = 0;

    function getLightboxImages() {
        const box = document.getElementById('customLightbox');
        if (!box || !box.dataset.lightboxImages) {
            return [];
        }
        try {
            const parsed = JSON.parse(box.dataset.lightboxImages);
            return Array.isArray(parsed) ? parsed : [];
        } catch (_err) {
            return [];
        }
    }

    const lightboxImages = getLightboxImages();

    function ensureLightboxOnBody() {
        const box = document.getElementById('customLightbox');
        if (box && box.parentNode !== document.body) {
            document.body.appendChild(box);
        }
        return box;
    }

    function updateLightboxUI() {
        const mainImg = document.getElementById('lightboxImg');
        const counter = document.getElementById('lightboxCounter');
        const prevBtn = document.getElementById('lightboxPrevBtn');
        const nextBtn = document.getElementById('lightboxNextBtn');
        const hasMultiple = lightboxImages.length > 1;

        if (mainImg && lightboxImages[currentImgIndex]) {
            mainImg.src = lightboxImages[currentImgIndex];
        }
        if (counter) {
            counter.textContent = lightboxImages.length ? (currentImgIndex + 1) + ' / ' + lightboxImages.length : '';
        }
        if (prevBtn) {
            prevBtn.classList.toggle('hidden', !hasMultiple);
        }
        if (nextBtn) {
            nextBtn.classList.toggle('hidden', !hasMultiple);
        }
    }

    function openLightbox(index) {
        const box = ensureLightboxOnBody();
        if (!box || !lightboxImages.length) return;
        currentImgIndex = Math.max(0, Math.min(index, lightboxImages.length - 1));
        updateLightboxUI();
        box.classList.remove('hidden');
        document.documentElement.classList.add('tsf-lightbox-open');
        document.body.classList.add('tsf-lightbox-open');
    }

    function closeLightbox() {
        const box = document.getElementById('customLightbox');
        if (!box) return;
        box.classList.add('hidden');
        document.documentElement.classList.remove('tsf-lightbox-open');
        document.body.classList.remove('tsf-lightbox-open');
    }

    function nextLightboxImage() {
        if (lightboxImages.length <= 1) return;
        currentImgIndex = (currentImgIndex + 1) % lightboxImages.length;
        updateLightboxUI();
    }

    function prevLightboxImage() {
        if (lightboxImages.length <= 1) return;
        currentImgIndex = (currentImgIndex - 1 + lightboxImages.length) % lightboxImages.length;
        updateLightboxUI();
    }

    window.openLightbox = openLightbox;
    window.closeLightbox = closeLightbox;
    window.nextLightboxImage = nextLightboxImage;
    window.prevLightboxImage = prevLightboxImage;

    window.addEventListener('keydown', function (e) {
        const box = document.getElementById('customLightbox');
        if (box && !box.classList.contains('hidden')) {
            if (e.key === 'Escape') closeLightbox();
            if (e.key === 'ArrowRight') nextLightboxImage();
            if (e.key === 'ArrowLeft') prevLightboxImage();
        }
    });

    const box = document.getElementById('customLightbox');
    if (box) {
        let touchStartX = 0;
        let touchStartY = 0;

        box.addEventListener('touchstart', function (e) {
            if (!e.changedTouches || !e.changedTouches.length) return;
            touchStartX = e.changedTouches[0].screenX;
            touchStartY = e.changedTouches[0].screenY;
        }, { passive: true });

        box.addEventListener('touchend', function (e) {
            if (!e.changedTouches || !e.changedTouches.length || lightboxImages.length <= 1) return;
            const deltaX = e.changedTouches[0].screenX - touchStartX;
            const deltaY = e.changedTouches[0].screenY - touchStartY;
            if (Math.abs(deltaX) > 45 && Math.abs(deltaX) > Math.abs(deltaY)) {
                if (deltaX < 0) {
                    nextLightboxImage();
                } else {
                    prevLightboxImage();
                }
            }
        }, { passive: true });
    }
})();
