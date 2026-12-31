import { css } from "lit";

export const stageStyles = css`
  .stage {
    display: flex;
    position: relative;
    isolation: isolate;
    overflow: hidden;
    height: clamp(330px, 45cqw, 550px);
    padding: 0 4%;
    background:
      linear-gradient(transparent 77%, #ffffff05 77.3%, transparent 98%),
      radial-gradient(ellipse at 50% 70%, #1a1b26, #0b0c13 72%, #090a10);
  }
  .pendant {
    --light: 0 0 0;
    --level: 0;
    --size: 9.5cqw;
    --height: 45%;
    flex: 1;
    position: relative;
    display: flex;
    justify-content: center;
  }
  .pendant:nth-child(2) {
    --height: 60%;
  }
  .pendant:nth-child(3) {
    --height: 36%;
  }
  .pendant:nth-child(4) {
    --height: 54%;
  }
  .pendant:nth-child(5) {
    --height: 40%;
  }
  .pendant:nth-child(6) {
    --height: 57%;
  }
  .cord,
  .socket,
  .globe,
  .pool,
  .pendant::before,
  .globe::before,
  .socket::before {
    position: absolute;
    content: "";
  }
  .pendant::before,
  .pool {
    z-index: -1;
    top: var(--height);
    transform: translateY(-50%);
    width: calc(5.5 * var(--size));
    aspect-ratio: 1;
    background: radial-gradient(
      closest-side,
      rgb(var(--light) / 0.48),
      rgb(var(--light) / 0.15) 40%,
      rgb(var(--light) / 0.05) 65%,
      transparent
    );
    mix-blend-mode: screen;
  }
  .pool {
    top: 85%;
    width: calc(3.5 * var(--size));
    aspect-ratio: 4;
    opacity: 0.58;
  }
  .cord {
    top: 0;
    width: max(2px, calc(0.034 * var(--size)));
    height: var(--height);
    background: linear-gradient(
      90deg,
      #020307,
      #3c3b42 38%,
      #101117 70%,
      #030307
    );
    box-shadow: 1px 0 1px #0005;
  }
  .socket {
    top: calc(var(--height) - 0.82 * var(--size));
    width: calc(0.29 * var(--size));
    height: calc(0.4 * var(--size));
    background:
      linear-gradient(
        transparent 65%,
        #0007 70%,
        #fff2 73%,
        transparent 76%,
        rgb(var(--light) / 0.5)
      ),
      linear-gradient(
        90deg,
        #121216,
        #535058 17%,
        #28272e 40%,
        #101015 76%,
        #38363c
      );
    border-radius: 22% 22% 8% 8% / 10% 10% 4% 4%;
    box-shadow: inset 0 1px 1px #ffffff38;
  }
  .socket::before {
    bottom: 100%;
    left: 31%;
    width: 38%;
    height: 22%;
    border-radius: 24% 24% 0 0;
    background: linear-gradient(
      90deg,
      #121216,
      #48454b 20%,
      #111116 65%,
      #25242a
    );
  }
  .globe {
    top: var(--height);
    transform: translateY(-50%);
    width: var(--size);
    aspect-ratio: 1;
    border-radius: 50%;
    background:
      radial-gradient(circle at 42% 35%, #ffffff15, transparent 78%),
      rgb(var(--light));
    border: 1px solid #ffffff0f;
    box-sizing: border-box;
    box-shadow:
      0 0 calc(0.28 * var(--size)) rgb(var(--light) / 0.48),
      0 0 var(--size) rgb(var(--light) / 0.42);
  }
  .globe::before {
    inset: 0;
    border-radius: inherit;
    opacity: var(--level);
    background:
      radial-gradient(ellipse at 34% 22%, #ffffff78, transparent 18%),
      radial-gradient(
        circle at 48% 54%,
        #fffffff0,
        #ffffff96 40%,
        #ffffff24 62%,
        #0002 74%
      );
    box-shadow: inset 0 0 calc(0.07 * var(--size)) #ffffff8a;
  }
  @container (max-width: 600px) {
    .stage {
      height: clamp(300px, 90cqw, 400px);
    }
    .pendant {
      --size: 14cqw;
    }
    .pendant:nth-child(odd) {
      --height: 34%;
    }
    .pendant:nth-child(even) {
      --height: 61%;
    }
  }
`;
