export async function openPlanning(page) {
  const commands = page.getByRole('button', { name: 'Thêm lệnh trợ lý viết', exact: true });
  const firstChapterPlanning = page.getByRole('button', { name: 'Lập kế hoạch truyện trước', exact: true });
  await commands.or(firstChapterPlanning).first().waitFor();
  if (await firstChapterPlanning.isVisible()) {
    await firstChapterPlanning.click();
    return;
  }
  await commands.click();
  await page.getByRole('menuitem', { name: 'Lập kế hoạch truyện', exact: true }).click();
}

export const backToDraftButton = page => page.getByRole('button', { name: 'Quay lại bản thảo', exact: true });
