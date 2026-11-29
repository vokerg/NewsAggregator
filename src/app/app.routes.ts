import { Routes } from "@angular/router";

export const routes: Routes = [
  { path: "", pathMatch: "full", redirectTo: "news" },
  {
    path: "news",
    title: "Latest news | NewsAggregator",
    loadComponent: () =>
      import("./features/news-feed/news-feed.page").then(
        (module) => module.NewsFeedPage,
      ),
  },
  {
    path: "news/:id",
    title: "Article | NewsAggregator",
    loadComponent: () =>
      import("./features/news-detail/news-detail.page").then(
        (module) => module.NewsDetailPage,
      ),
  },
  {
    path: "sources",
    title: "Sources | NewsAggregator",
    loadComponent: () =>
      import("./features/source-browser/source-browser.page").then(
        (module) => module.SourceBrowserPage,
      ),
  },
  {
    path: "digests",
    title: "Daily digests | NewsAggregator",
    loadComponent: () =>
      import("./features/digests/digest-list.page").then(
        (module) => module.DigestListPage,
      ),
  },
  {
    path: "digests/:day/:perspective",
    title: "Daily digest | NewsAggregator",
    loadComponent: () =>
      import("./features/digests/digest-detail.page").then(
        (module) => module.DigestDetailPage,
      ),
  },
  {
    path: "digests/rossiya-24",
    title: "Russian state-aligned outlook | NewsAggregator",
    loadComponent: () =>
      import("./features/rossiya-outlook/rossiya-outlook.page").then(
        (module) => module.RossiyaOutlookPage,
      ),
  },
  { path: "**", redirectTo: "news" },
];
