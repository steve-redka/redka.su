// Lightbox. Without JS the thumbnails simply link to the full image.
const figures = [...document.querySelectorAll('.wall figure')];
const view = document.querySelector('.view');
const img = view.querySelector('img');
const text = view.querySelector('p');
let current = 0;

function show(i) {
  current = (i + figures.length) % figures.length;
  const f = figures[current];
  const title = f.querySelector('b').textContent;
  img.src = f.querySelector('a').href;
  img.alt = title;
  text.textContent = [title, f.querySelector('figcaption span').textContent.trim()].filter(Boolean).join('. ');
  history.replaceState(null, '', '#' + f.id);
  if (!view.open) view.showModal();
}

figures.forEach((f, i) => f.querySelector('a').addEventListener('click', e => {
  if (e.ctrlKey || e.metaKey || e.shiftKey) return;
  e.preventDefault();
  show(i);
}));
view.querySelector('.prev').onclick = () => show(current - 1);
view.querySelector('.next').onclick = () => show(current + 1);
view.querySelector('.close').onclick = () => view.close();
view.addEventListener('click', e => { if (e.target === view) view.close(); });
view.addEventListener('keydown', e => {
  if (e.key === 'ArrowLeft') show(current - 1);
  if (e.key === 'ArrowRight') show(current + 1);
});
view.addEventListener('close', () => history.replaceState(null, '', location.pathname));

const linked = figures.findIndex(f => '#' + f.id === location.hash);
if (linked >= 0) show(linked);
