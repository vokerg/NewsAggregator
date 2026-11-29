import { ChangeDetectionStrategy, Component } from "@angular/core";
import { RouterLink } from "@angular/router";

@Component({
  imports: [RouterLink],
  templateUrl: "./rossiya-outlook.page.html",
  styleUrl: "./rossiya-outlook.page.css",
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class RossiyaOutlookPage {}
