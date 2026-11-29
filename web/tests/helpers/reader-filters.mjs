export const catalogFilterTrigger = page => page.getByRole('button', { name: /Bộ lọc(?: \(\d+\))?$/ });

export async function openCatalogFilters(page) {
  const drawer = page.getByRole('dialog', { name: 'Bộ lọc', exact: true });
  if (await drawer.isVisible()) return drawer;
  const trigger = catalogFilterTrigger(page);
  if (await trigger.isVisible()) {
    await trigger.click();
    return drawer;
  }
  return page.getByRole('complementary', { name: 'Bộ lọc truyện', exact: true });
}

export async function catalogFilterCheckbox(page, name) {
  return (await openCatalogFilters(page)).getByRole('checkbox', { name, exact: true });
}

export async function catalogStatusRadio(page, name) {
  return (await openCatalogFilters(page)).getByRole('radio', { name, exact: true });
}
