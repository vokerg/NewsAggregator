import { RU_STATE_LABEL } from "../../core/models/news-filtering";

const PERSPECTIVES: Readonly<Record<string, string>> = {
  "dk-media": "Danish media",
  "md-media": "Moldovan media",
  "ua-media": "Ukrainian media",
  "ru-independent-media": "Russian independent media",
  "ru-state-media": RU_STATE_LABEL,
};

export function perspectiveName(id: string): string {
  return Object.hasOwn(PERSPECTIVES, id) ? PERSPECTIVES[id] : id;
}
