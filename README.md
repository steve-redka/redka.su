# redka.su

Portfolio of the painter Nikolai Redka. Jekyll site, deployed to GitHub Pages by GitHub Actions.

## Run locally

    bundle install
    bundle exec jekyll serve

## Content

- `about.md` - about page
- `_data/contacts.yml` - contacts in the navbar, entries without a url are hidden
- `_data/works.yml` - all paintings: title, material, size, year, categories, tags
- `_data/categories.yml` - gallery folders and their covers

A painting tagged `в наличии` appears on `/tags/v-nalichii/`. To remove one from the site, set `hidden: true`.

## Adding paintings

Put the originals into `raw/<category>/` (not committed) and run `scripts/import.py`.
It needs ImageMagick 6 and Python with PyYAML. Existing entries in `works.yml` are left as they are.

- `scripts/import.py --review` lists captions that need checking
- `scripts/import.py --force` rebuilds all images

## Deploy

1. Repository Settings > Pages: set Source to "GitHub Actions" and the custom domain to `redka.su`.
2. At the registrar, point the A records of `redka.su` to 185.199.108.153, 185.199.109.153, 185.199.110.153 and 185.199.111.153.
3. Push to `main`. Enable "Enforce HTTPS" once the certificate is issued.
