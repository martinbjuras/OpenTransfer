/**
 * Auto-detects the GitHub repository when hosted on GitHub Pages (*.github.io/<repo>)
 * and wires the macOS / Windows download buttons directly to the latest GitHub Release assets.
 */
(function () {
  function detectRepo() {
    const host = window.location.hostname || '';
    const pathParts = (window.location.pathname || '').split('/').filter(Boolean);

    if (host.endsWith('.github.io')) {
      const owner = host.replace(/\.github\.io$/, '');
      const repo = pathParts[0] || 'OpenTransfer';
      return { owner, repo };
    }
    return null;
  }

  function detectOS() {
    const ua = navigator.userAgent || '';
    if (/Win/i.test(ua)) return 'windows';
    if (/Mac/i.test(ua)) return 'mac';
    return 'mac';
  }

  const macBtn = document.getElementById('btn-mac');
  const winBtn = document.getElementById('btn-win');
  const actionsWrap = document.getElementById('download-actions');
  const versionBadge = document.getElementById('version-badge');
  const navGithub = document.getElementById('nav-github');
  const sourceLink = document.getElementById('source-link');
  const allReleasesLink = document.getElementById('all-releases-link');

  // Highlight visitor's OS button first
  if (detectOS() === 'windows' && actionsWrap && winBtn && macBtn) {
    winBtn.classList.remove('btn-secondary');
    winBtn.classList.add('btn-primary');
    macBtn.classList.remove('btn-primary');
    macBtn.classList.add('btn-secondary');
    actionsWrap.insertBefore(winBtn, macBtn);
  }

  const repoInfo = detectRepo();
  if (!repoInfo) {
    return;
  }

  const repoUrl = `https://github.com/${repoInfo.owner}/${repoInfo.repo}`;
  const releasesUrl = `${repoUrl}/releases`;
  if (navGithub) navGithub.href = repoUrl;
  if (sourceLink) sourceLink.href = repoUrl;
  if (allReleasesLink) allReleasesLink.href = releasesUrl;
  if (macBtn) macBtn.href = `${releasesUrl}/latest`;
  if (winBtn) winBtn.href = `${releasesUrl}/latest`;

  fetch(`https://api.github.com/repos/${repoInfo.owner}/${repoInfo.repo}/releases/latest`)
    .then((res) => (res.ok ? res.json() : null))
    .then((release) => {
      if (!release) return;
      if (release.tag_name && versionBadge) {
        versionBadge.textContent = release.tag_name;
      }
      const assets = Array.isArray(release.assets) ? release.assets : [];
      const macDmg = assets.find((a) => /\.dmg$/i.test(a.name));
      const macZip = assets.find((a) => /macOS.*\.zip$/i.test(a.name));
      const winExe = assets.find((a) => /\.exe$/i.test(a.name));

      const macAsset = macDmg || macZip;
      if (macAsset && macBtn) {
        macBtn.href = macAsset.browser_download_url;
        const ext = macAsset.name.endsWith('.dmg') ? '.dmg' : '.zip';
        macBtn.textContent = `Download for macOS (${ext})`;
      }
      if (winExe && winBtn) {
        winBtn.href = winExe.browser_download_url;
        winBtn.textContent = 'Download for Windows (.exe)';
      }
    })
    .catch(() => {
      // Graceful fallback to releasesUrl already set above
    });
})();
